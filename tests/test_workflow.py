import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from docx.shared import Cm
from scripts import init_project, md_to_docx

ROOT = Path(__file__).resolve().parents[1]


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'prompts').mkdir()
        for name in ('config_schema.yaml', 'state_schema.json'):
            (self.root / 'prompts' / name).write_bytes((ROOT / 'prompts' / name).read_bytes())
        self.patcher = patch.object(init_project, 'ROOT_DIR', self.root)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_initialized_steps_match_prompt_files(self):
        init_project.init_project('첫-작품')
        state = json.loads((self.root / 'projects/첫-작품/state.json').read_text())
        for number, step in state['steps'].items():
            agent = step['agent'].split('+')[0]
            self.assertTrue((ROOT / f"prompts/{agent}/step_{int(number):02d}_{step['name']}.md").is_file(), number)

    def test_invalid_names_do_not_create_files(self):
        for name in ('../escaped', str(self.root / 'absolute'), 'nested/name', '..', '.', '', '   ', 'nested\\name'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    init_project.init_project(name)
        self.assertFalse((self.root / 'projects').exists())
        self.assertFalse((self.root / 'escaped').exists())
        self.assertFalse((self.root / 'absolute').exists())

    def test_existing_project_is_preserved(self):
        init_project.init_project('existing')
        config = self.root / 'projects/existing/config.yaml'
        config.write_text('title: keep me\n')
        with self.assertRaises(SystemExit):
            init_project.init_project('existing')
        self.assertEqual(config.read_text(), 'title: keep me\n')


class ExportTests(unittest.TestCase):
    def test_internal_labels_are_omitted_but_bracketed_action_survives(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'script.md'
            output = Path(temp) / 'script.docx'
            source.write_text(
                '[최종: 시나리오]\n# 제목\n[STEP 7: 1고 합본]\n'
                '[STEP 7-1막]\nS#1. 방 / 낮\n[휴대폰 화면] 문이 열렸다.\n'
                '[STEP 7-2a]\nS#2. 거리 / 낮\n', encoding='utf-8')
            md_to_docx.create_screenplay_doc(source, output)
            text = [p.text for p in Document(output).paragraphs if p.text]
            self.assertEqual(text, ['제목', 'S#1. 방 / 낮',
                                    '[휴대폰 화면] 문이 열렸다.', 'S#2. 거리 / 낮'])

    def test_prompt_dialogue_uses_left_indentation(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'script.md'
            output = Path(temp) / 'script.docx'
            source.write_text('      민준   안녕.\n             ...반가워.\n', encoding='utf-8')
            md_to_docx.create_screenplay_doc(source, output)
            doc = Document(output)
            for paragraph in doc.paragraphs[:2]:
                self.assertEqual(paragraph.style.name, 'Dialogue')
                self.assertGreater(paragraph.style.paragraph_format.left_indent, 0)

    def test_docx_is_a4_and_preserves_content(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'script.md'
            output = Path(temp) / 'script.docx'
            source.write_text('# 제목\nS#1. 방 / 낮\n창문이 열린다.\n', encoding='utf-8')
            md_to_docx.create_screenplay_doc(source, output)
            doc = Document(output)
            section = doc.sections[0]
            self.assertAlmostEqual(section.page_width / Cm(1), 21, places=2)
            self.assertAlmostEqual(section.page_height / Cm(1), 29.7, places=2)
            self.assertEqual([p.text for p in doc.paragraphs if p.text], ['제목', 'S#1. 방 / 낮', '창문이 열린다.'])
            self.assertEqual(doc.paragraphs[1].style.name, 'SceneHeading')


if __name__ == '__main__':
    unittest.main()


class PipelineCustomizationTests(unittest.TestCase):
    PRESETS = ('horror', 'commercial', 'drama', 'action', 'thriller', 'comedy')
    AXES = ('tone', 'structure_notes', 'dialogue_mode', 'critic_focus')

    def test_genre_presets_define_all_axes(self):
        import yaml
        presets = yaml.safe_load((ROOT / 'prompts/genre_presets.yaml').read_text(encoding='utf-8'))
        self.assertEqual(set(presets), set(self.PRESETS))
        for name in self.PRESETS:
            for axis in self.AXES:
                with self.subTest(preset=name, axis=axis):
                    self.assertTrue(presets[name].get(axis))

    def test_four_checkpoints_have_prompts(self):
        state = json.loads((ROOT / 'prompts/state_schema.json').read_text(encoding='utf-8'))
        expected = {'A': (2, 'beat_sheet'), 'B': (5, 'treatment'),
                    'C': (6, 'scene_list'), 'D': (7, 'first_draft')}
        self.assertEqual(set(state['checkpoints']), set(expected))
        for cid, (step, target) in expected.items():
            cp = state['checkpoints'][cid]
            self.assertEqual((cp['after_step'], cp['target']), (step, target))
            self.assertTrue((ROOT / f'prompts/critic/checkpoint_{cid.lower()}.md').is_file())

    def test_references_copied_from_skill(self):
        base = ROOT / 'references/screenplay-writer'
        for name in ('SKILL.md', 'references/save-the-cat-beats.md', 'references/genre-conventions.md',
                     'references/dialogue-techniques.md', 'references/character-arc.md',
                     'references/scene-sequence-templates.md'):
            self.assertTrue((base / name).is_file(), name)


class InitGenreTests(ProjectTests):
    def test_genre_is_written_to_config(self):
        init_project.init_project('장르-작품', 'horror')
        config = (self.root / 'projects/장르-작품/config.yaml').read_text(encoding='utf-8')
        self.assertIn('genre_preset: horror', config)

    def test_unknown_genre_is_rejected(self):
        with self.assertRaises(ValueError):
            init_project.init_project('bad', 'romance')
        self.assertFalse((self.root / 'projects/bad').exists())

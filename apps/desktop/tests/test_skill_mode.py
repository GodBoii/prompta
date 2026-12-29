"""Skill mode: the Prompt / Skill switch, the skill request, its result, history and saving."""

import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile

os.environ['PROMPTA_STATE_FILE'] = os.path.join(tempfile.mkdtemp(), 'generator.json')  # never the real app state
from PyQt6.QtCore import QSettings

QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, tempfile.mkdtemp())  # never real prefs
os.environ['PROMPTA_LOG_DIR'] = tempfile.mkdtemp()
os.environ['PROMPTA_MODELS_DIR'] = tempfile.mkdtemp()

import gc
import json
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton, QToolButton

from app import PromptaWindow
from ui.settings.generator_settings import GeneratorSettings
from services.history import HistoryStore
from ui.views.history_view import HistoryView
from services.run_request import skill_review_request
from services.skill_mode import CHECK_TASK, PROMPT_MODE, SKILL_MODE, WRITE_TASK
from ui.views.result_view import Disclosure
from services.skill_files import (
    agent_dirs,
    eval_files,
    extra_files,
    install_skill,
    plan_install,
    plugin_skill,
    save_skill,
    zip_skill,
)
from ui.views.skill_view import SkillView
from ui.components.widgets import PromptEdit
from ui.views.skill_view import fix_diff
from ui.views.skill_view import tests_block as skill_tests_block

SKILL = {
    'skill': (
        '---\nname: summarizing-notes\ndescription: Summarizes notes. Use when notes are shared.\n---\n\n# Notes\n'
    ),
    'name': 'summarizing-notes',
    'description': 'Summarizes notes. Use when notes are shared.',
    'surface': 'portable',
    'check': {'valid': True, 'errors': [], 'warnings': ['a warning']},
    'repaired': False,
    'rules': [
        {
            'id': 'r',
            'rule_text': 'Rule text.',
            'source_url': 'https://agentskills.io/specification',
            'source_title': 'Spec',
        }
    ],
    'verifiedAt': '2026-11-14',
    'usage': {'calls': 1, 'inputTokens': 10, 'outputTokens': 20},
}


class SkillModeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = HistoryStore(Path(self.temp.name) / 'history.sqlite3')
        self.patches = [
            patch('app.HistoryStore', return_value=self.store),
            patch('app.load_local_providers', return_value={}),
            patch.multiple(
                'services.keychain', load=Mock(return_value=''), save=Mock(return_value=True), forget=Mock()
            ),
            patch('ui.settings.generator_settings.ModelsLoader'),
            patch.object(GeneratorSettings, 'load_models'),
            patch.object(PromptaWindow, 'load_techniques'),
        ]
        for p in self.patches:
            p.start()
        self.window = PromptaWindow()

    def tearDown(self):
        self.window.close()
        for p in reversed(self.patches):
            p.stop()
        GeneratorSettings._running_loaders.clear()
        gc.collect()
        self.app.processEvents()
        self.temp.cleanup()

    def test_only_prompt_and_skill_tabs_are_visible(self):
        w = self.window
        w.show()
        visible = [b.text() for b in w.mode_switch.buttons.buttons() if b.isVisible()]
        self.assertEqual(visible, ['Prompt', 'Skill'])

    def test_switch_swaps_prompt_controls_for_skill_ones_and_back(self):
        w = self.window
        w.show()
        self.assertFalse(w.surface_selector.isVisible())
        w.mode_switch.set_mode(SKILL_MODE)
        self.assertTrue(w.surface_selector.isVisible() and w.skill_view.isVisible())
        for widget in (w.target_selector, w.execution_profile, w.technique_panel, w.result_column):
            self.assertFalse(widget.isVisible())
        self.assertTrue(w.run_button.text().startswith('Build skill'))
        w.mode_switch.set_mode('prompt')
        self.assertTrue(w.target_selector.isVisible() and w.result_column.isVisible())
        self.assertTrue(w.run_button.text().startswith('Build prompt'))

    def test_skill_request_carries_only_the_skill_fields(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w.surface_selector.set_surface('claudeCode')
        w.thoughts.setPlainText('a skill for meeting notes')
        with (
            patch.object(w.generator, 'request', return_value=({'provider': 'ollama', 'model': 'm'}, '')),
            patch('app.Worker') as worker,
        ):
            w.run_pipeline()
        payload = worker.call_args.args[0]
        self.assertEqual(
            payload,
            {'thoughts': 'a skill for meeting notes', 'provider': 'ollama', 'model': 'm', 'skill': 'claudeCode'},
        )

    def test_result_renders_saves_to_history_and_restores(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w.thoughts.setPlainText('notes skill')
        w._active_thoughts = 'notes skill'
        w.on_finished({'ok': True, 'skill': dict(SKILL)})
        self.assertEqual(w.skill_view.editor.toPlainText(), SKILL['skill'])
        self.assertIn('summarizing-notes', w.status.text())
        saved = self.store.load()[0]
        self.assertEqual((saved['kind'], saved['payload']['name']), ('skill', 'summarizing-notes'))
        w.mode_switch.set_mode('prompt')
        w._render_history_entry({'kind': 'skill', 'thoughts': 'notes skill', 'payload': dict(SKILL)})
        self.assertEqual(w.mode_switch.mode(), SKILL_MODE)
        self.assertEqual(w.skill_view.editor.toPlainText(), SKILL['skill'])

    def test_test_requests_and_review_show_under_the_file_and_survive_history(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w._active_thoughts = 'notes skill'
        payload = dict(SKILL, reviewed=True, tests={'trigger': ['sum up these notes'], 'skip': ['write notes for me']})
        w.on_finished({'ok': True, 'skill': payload})
        texts = [label.text() for label in w.skill_view.findChildren(QLabel)]
        self.assertTrue(any('· reviewed' in t for t in texts), texts)
        buttons = [b.text() for b in w.skill_view.findChildren(QToolButton)]
        self.assertTrue(any(b.endswith('Try it: 1 requests should load it, 1 should not') for b in buttons), buttons)
        self.assertIn('✓  sum up these notes', texts)
        self.assertIn('✗  write notes for me', texts)
        w._render_history_entry(
            {'kind': 'skill', 'thoughts': 'notes skill', 'payload': self.store.load()[0]['payload']}
        )
        self.assertEqual(self.try_it_lines(w), ['✓  sum up these notes', '✗  write notes for me'], 'kept in history')
        w.on_finished({'ok': True, 'skill': dict(SKILL)})
        self.assertIsNone(self.try_it_lines(w), 'no block when the run gave no requests')

    @staticmethod
    def try_it_lines(w):
        """The lines of the shown "Try it" block, or None when there is none."""
        blocks = [
            d
            for d in w.skill_view.findChildren(Disclosure)
            if d.isVisibleTo(w.skill_view) and 'Try it' in d.button.text()
        ]
        return [label.text() for label in blocks[0].findChildren(QLabel)] if blocks else None

    def test_a_long_skill_grows_the_block_instead_of_scrolling_inside_it(self):
        w = self.window
        w.resize(1200, 800)
        w.show()
        w.mode_switch.set_mode(SKILL_MODE)
        long_skill = SKILL['skill'] + ''.join(f'- step {n}: a line of the workflow\n' for n in range(120))
        w.on_finished({'ok': True, 'skill': dict(SKILL, skill=long_skill)})
        for _ in range(3):
            self.app.processEvents()
        editor = w.skill_view.editor
        self.assertGreater(editor.height(), 460)  # taller than the old cap
        self.assertEqual(editor.verticalScrollBar().maximum(), 0)

    def test_opening_a_skill_leaves_the_prompt_side_alone(self):
        w = self.window
        w.prompt_version = 'v2'
        w.target_selector.set_target('claude', '')
        warns_before = len(w.result_column.findChildren(QLabel, 'warn'))
        w._on_history_opened({'kind': 'skill', 'thoughts': 'notes skill', 'payload': dict(SKILL)})
        self.assertEqual(w.target_selector.target(), 'claude')
        self.assertEqual(len(w.result_column.findChildren(QLabel, 'warn')), warns_before)

    def test_skill_button_ignores_prompt_card_edits(self):
        w = self.window
        card = Mock(change_count=Mock(return_value=2))
        w.assumptions_card = card
        w.mode_switch.set_mode(SKILL_MODE)
        self.assertEqual(w.run_button.text(), 'Build skill   ⌘↵')
        w.assumptions_card = None

    def test_skill_questions_show_as_a_card_and_rebuild_sends_the_edited_answers(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w.thoughts.setPlainText('notes skill')
        clarify = {'questions': [{'question': 'Which language?', 'default': 'English'}], 'assumptions': ['No badges']}
        w._active_thoughts = 'notes skill'
        w.on_finished({'ok': True, 'skill': {**SKILL, 'clarify': clarify}})
        card = w.assumptions_card
        self.assertIsNotNone(card, 'the questions the skill was written on are shown')
        self.assertEqual(w.run_button.text(), 'Build skill   ⌘↵')
        card.question_answers[0][1].setText('Russian')
        self.assertEqual(w.run_button.text(), 'Rebuild · 1 change   ⌘↵')
        model = ({'provider': 'ollama', 'model': 'test-model'}, '')  # other tests leave a provider that needs a key
        with patch('app.Worker') as worker, patch.object(w.generator, 'request', return_value=model):
            w.worker = None
            w.run_pipeline()
            self.assertIsNotNone(worker.call_args, w.status.text())
            sent = worker.call_args.args[0]
            self.assertEqual(sent['skill'], 'portable')
            self.assertEqual(sent['clarify']['questions'], [{'question': 'Which language?', 'default': 'Russian'}])
            self.assertEqual(sent['clarify']['assumptions'], ['No badges'])
            self.assertNotIn('brief', sent)
            w.worker = None
        w.mode_switch.set_mode(PROMPT_MODE)
        self.assertIsNone(w.assumptions_card, 'the skill card stays with Skill mode')
        self.assertTrue(card.isHidden())
        w.mode_switch.set_mode(SKILL_MODE)
        self.assertIs(w.assumptions_card, card, 'and comes back with it')
        w.on_finished({'ok': True, 'skill': dict(SKILL)})
        self.assertIsNone(w.assumptions_card, 'a skill without questions drops the old card')

    def test_edits_go_into_the_skill_text_not_the_zero_shot_field(self):
        payload = dict(SKILL)
        HistoryView._apply_prompt_edit('skill', payload, 0, 'edited')
        self.assertEqual(payload['skill'], 'edited')
        self.assertNotIn('zeroShotPrompt', payload)
        self.assertEqual(payload['originalPrompts'], {'0': SKILL['skill']})

    def test_save_creates_a_folder_named_like_the_skill(self):
        path = save_skill(Path(self.temp.name), 'summarizing-notes', SKILL['skill'])
        self.assertEqual(path, Path(self.temp.name) / 'summarizing-notes' / 'SKILL.md')
        self.assertEqual(path.read_text(encoding='utf-8'), SKILL['skill'])

    def test_save_writes_the_shipped_files_and_evals_in_skill_creator_format(self):
        tests = {
            'trigger': ['summarize these notes'],
            'skip': ['write notes'],
            'tasks': [
                {
                    'prompt': 'Summarize: Ann ships Friday.',
                    'expected_output': 'One decision.',
                    'expectations': ['Names Ann'],
                }
            ],
        }
        payload = {
            **SKILL,
            'tests': tests,
            'files': {'scripts/check.py': 'print(1)\n', 'references/a.md': '# A\n', '../evil': 'x', 'top.md': 'x'},
        }
        files = {**extra_files(payload), **eval_files('summarizing-notes', tests)}
        self.assertEqual(
            sorted(files), ['evals/evals.json', 'evals/trigger-queries.json', 'references/a.md', 'scripts/check.py']
        )
        skill = save_skill(Path(self.temp.name), 'summarizing-notes', SKILL['skill'], files).parent
        evals = json.loads((skill / 'evals' / 'evals.json').read_text(encoding='utf-8'))
        self.assertEqual(
            evals,
            {
                'skill_name': 'summarizing-notes',
                'evals': [
                    {
                        'id': 1,
                        'prompt': 'Summarize: Ann ships Friday.',
                        'expected_output': 'One decision.',
                        'files': [],
                        'expectations': ['Names Ann'],
                    },
                ],
            },
        )
        queries = json.loads((skill / 'evals' / 'trigger-queries.json').read_text(encoding='utf-8'))
        self.assertEqual(
            queries,
            [
                {'query': 'summarize these notes', 'should_trigger': True},
                {'query': 'write notes', 'should_trigger': False},
            ],
        )
        self.assertTrue(os.access(skill / 'scripts' / 'check.py', os.X_OK))
        self.assertFalse((Path(self.temp.name) / 'evil').exists())
        block = skill_tests_block(tests)
        self.assertIn('1 test task (saved to evals/)', block.findChild(QToolButton).text())

    def test_the_view_offers_folder_zip_and_install_and_installs_the_edited_text(self):
        view = SkillView()
        view.render_skill({**SKILL, 'files': {'references/a.md': '# A\n'}}, source_thoughts='notes')
        links = [b.text() for b in view.findChildren(QPushButton) if b.objectName() == 'textLink']
        self.assertEqual(links[:4], ['Save as folder…', 'Save as zip…', 'Save as plugin…', 'Install for agents'])
        view.editor.setPlainText(SKILL['skill'] + 'edited\n')
        home = Path(self.temp.name) / 'home'
        (home / '.claude/skills').mkdir(parents=True)
        yes = QMessageBox.StandardButton.Yes
        with patch.object(QMessageBox, 'question', return_value=yes) as asked, patch.object(QMessageBox, 'information'):
            view.install(home)
        self.assertIn('.claude/skills', asked.call_args.args[2])
        link = home / '.claude/skills/summarizing-notes'
        self.assertTrue((link / 'SKILL.md').read_text(encoding='utf-8').endswith('edited\n'))
        self.assertTrue((link / 'references/a.md').exists())
        view.deleteLater()

    def test_install_never_writes_through_a_symlinked_shared_copy(self):
        home = Path(self.temp.name) / 'home'
        repo = Path(self.temp.name) / 'repo' / 'summarizing-notes'
        repo.mkdir(parents=True)
        (repo / 'SKILL.md').write_text('the repo copy\n', encoding='utf-8')
        (home / '.agents/skills').mkdir(parents=True)
        (home / '.agents/skills/summarizing-notes').symlink_to(repo, target_is_directory=True)
        (home / '.gemini/config/skills').mkdir(parents=True)
        (home / '.gemini/antigravity').mkdir(parents=True)
        (home / '.gemini/antigravity/skills').symlink_to(home / '.gemini/config/skills', target_is_directory=True)
        self.assertEqual(agent_dirs(home), [home / '.gemini/config/skills'], 'one real folder, linked once')
        install_skill('summarizing-notes', SKILL['skill'], {}, home)
        self.assertEqual((repo / 'SKILL.md').read_text(encoding='utf-8'), 'the repo copy\n')
        shared = home / '.agents/skills/summarizing-notes'
        self.assertFalse(shared.is_symlink())
        self.assertEqual((shared / 'SKILL.md').read_text(encoding='utf-8'), SKILL['skill'])
        moved = list((home / '.agents/skills-backup').glob('*/*'))
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0].is_symlink(), 'only the link was moved')

    def test_shipped_files_are_shown_editable_and_edits_reach_saving_and_history(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        tests = {
            'trigger': ['t'],
            'skip': [],
            'tasks': [{'prompt': 'Do it.', 'expected_output': '', 'expectations': ['Done']}],
        }
        payload = {**SKILL, 'tests': tests, 'files': {'scripts/check.py': 'print(1)\n', 'references/a.md': '# A\n'}}
        w.on_finished({'ok': True, 'skill': payload})
        view = w.skill_view
        editors = {e.accessibleName(): e for e in view.findChildren(PromptEdit)}
        self.assertEqual(set(editors), {'SKILL.md', 'references/a.md', 'scripts/check.py'})
        editors['scripts/check.py'].setPlainText('print(2)\n')
        self.assertEqual(view.file_texts['scripts/check.py'], 'print(2)\n')
        w.history.save_edits()
        entry = w.history.items[w.history.shown_entry]
        self.assertEqual(entry['payload']['files']['scripts/check.py'], 'print(2)\n', 'variant 2 is the second path')
        self.assertEqual(entry['payload']['originalPrompts'], {'2': 'print(1)\n'})
        self.assertEqual(self.store.load()[-1]['payload']['files']['scripts/check.py'], 'print(2)\n')
        # The test run takes the files as edited; its result is shown and kept with the entry.
        with (
            patch.object(w.generator, 'request', return_value=({'provider': 'ollama', 'model': 'm'}, '')),
            patch('app.Worker') as worker,
        ):
            run = next(b for b in view.findChildren(QPushButton) if b.text().startswith('Run test tasks'))
            run.click()
        sent = worker.call_args.args[0]
        self.assertEqual(sent['skillEvals']['files']['scripts/check.py'], 'print(2)\n')
        self.assertEqual(sent['skillEvals']['tasks'], tests['tasks'])
        self.assertEqual(sent['model'], 'm')
        side = lambda ok: {
            'output': 'x',
            'passed': int(ok),
            'results': [{'text': 'Done', 'passed': ok, 'evidence': 'e'}],
        }
        result = {
            'runs': [{'id': 1, 'prompt': 'Do it.', 'withSkill': side(True), 'withoutSkill': side(False)}],
            'summary': {'withSkill': {'passed': 1, 'total': 1}, 'withoutSkill': {'passed': 0, 'total': 1}},
        }
        w.on_skill_evals_finished({'ok': True, 'skillEvals': {**result, 'usage': {'calls': 4}}})
        self.assertIn('1/1', w.status.text())
        titles = [b.text() for b in view.findChildren(QToolButton)]
        self.assertTrue(any('1 of 1 expectations pass with the skill, 0 of 1 without' in t for t in titles), titles)
        self.assertEqual(self.store.load()[-1]['payload']['evalRun'], result)
        # Reopened from history, the run and the edited file come back.
        w._render_history_entry(self.store.load()[-1])
        self.assertTrue(any('0 of 1 without' in b.text() for b in w.skill_view.findChildren(QToolButton)))
        self.assertEqual(w.skill_view.file_texts['scripts/check.py'], 'print(2)\n')

    def test_zip_and_install_carry_the_evals_too(self):
        tests = {
            'trigger': ['t'],
            'skip': [],
            'tasks': [{'prompt': 'Do it.', 'expected_output': '', 'expectations': ['Done']}],
        }
        view = SkillView()
        view.render_skill({**SKILL, 'tests': tests})
        archive = Path(self.temp.name) / 'out.zip'
        with patch('ui.views.skill_view.QFileDialog.getSaveFileName', return_value=(str(archive), '')):
            view.save_zip()
        with zipfile.ZipFile(archive) as z:
            self.assertIn('summarizing-notes/evals/evals.json', z.namelist())
            self.assertIn('summarizing-notes/evals/trigger-queries.json', z.namelist())
        home = Path(self.temp.name) / 'home'
        with (
            patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes),
            patch.object(QMessageBox, 'information'),
        ):
            view.install(home)
        self.assertTrue((home / '.agents/skills/summarizing-notes/evals/evals.json').exists())
        view.deleteLater()

    def test_plugin_folder_validates_as_a_claude_code_plugin(self):
        root = plugin_skill(
            Path(self.temp.name),
            'summarizing-notes',
            SKILL['description'],
            SKILL['skill'],
            {'references/a.md': '# A\n'},
        )
        self.assertEqual(root.name, 'summarizing-notes-plugin')
        manifest = json.loads((root / '.claude-plugin/plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(
            manifest, {'name': 'summarizing-notes', 'description': SKILL['description'], 'version': '0.1.0'}
        )
        market = json.loads((root / '.claude-plugin/marketplace.json').read_text(encoding='utf-8'))
        self.assertEqual(
            market['plugins'], [{'name': 'summarizing-notes', 'description': SKILL['description'], 'source': './'}]
        )
        self.assertTrue((root / 'skills/summarizing-notes/references/a.md').exists())
        self.assertIn(
            'claude plugin install summarizing-notes@summarizing-notes-marketplace', (root / 'README.md').read_text()
        )

    def test_zip_has_the_skill_folder_at_its_root(self):
        archive = zip_skill(
            Path(self.temp.name) / 's.zip', 'summarizing-notes', SKILL['skill'], {'scripts/check.py': 'print(1)\n'}
        )
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(sorted(z.namelist()), ['summarizing-notes/SKILL.md', 'summarizing-notes/scripts/check.py'])
            self.assertEqual(z.read('summarizing-notes/SKILL.md').decode(), SKILL['skill'])

    def test_install_writes_one_copy_and_links_it_into_existing_agent_folders(self):
        home = Path(self.temp.name) / 'home'
        for d in ('.claude/skills', '.codex/skills', '.hermes/profiles/books/skills'):
            (home / d).mkdir(parents=True)
        (home / '.codex/skills/summarizing-notes').mkdir()  # someone else's skill under the same name
        plan = plan_install('summarizing-notes', home)
        self.assertEqual(plan.conflicts, [home / '.codex/skills/summarizing-notes'])
        install_skill('summarizing-notes', SKILL['skill'], {'references/a.md': '# A\n'}, home)
        shared = home / '.agents/skills/summarizing-notes'
        self.assertEqual((shared / 'SKILL.md').read_text(encoding='utf-8'), SKILL['skill'])
        for d in ('.claude/skills', '.codex/skills', '.hermes/profiles/books/skills'):
            link = home / d / 'summarizing-notes'
            self.assertTrue(link.is_symlink(), d)
            self.assertEqual((link / 'references/a.md').read_text(encoding='utf-8'), '# A\n')
        self.assertFalse((home / '.cursor').exists(), 'an agent that is not installed gets nothing')
        self.assertEqual(
            len(list((home / '.agents/skills-backup').glob('*/*'))), 1, 'the old one is moved, not deleted'
        )
        # Installing again replaces only the shared copy; the links already point at it.
        self.assertEqual(plan_install('summarizing-notes', home).conflicts, [shared])

    def test_check_task_sends_the_dropped_skill_folder_and_shows_what_to_fix(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w.surface_selector.set_task(CHECK_TASK)
        self.assertTrue(w.run_button.text().startswith('Check skill'))
        self.assertIn('Paste a SKILL.md', w.thoughts.placeholderText())
        self.assertEqual(w.surface_selector.surface(), 'auto', 'a check reads the surface from the file')
        w.thoughts.setPlainText('grade eval runs')
        files = [
            {'path': 'grading/SKILL.md', 'content': SKILL['skill']},
            {'path': 'grading/agents/grader.md', 'content': '# Grader\n'},
            {'path': 'notes.txt', 'content': 'not in the skill'},
        ]
        with (
            patch.object(w.attachments, 'files', return_value=files),
            patch.object(w.generator, 'request', return_value=({'provider': 'ollama', 'model': 'm'}, '')),
            patch('app.Worker') as worker,
        ):
            w.run_pipeline()
        sent = worker.call_args.args[0]
        self.assertEqual(
            sent['skillReview'],
            {'skill': SKILL['skill'], 'files': {'agents/grader.md': '# Grader\n'}, 'intent': 'grade eval runs'},
        )
        self.assertNotIn('files', sent, 'the skill is not sent again as project reference')
        finding = lambda id_, status, severity, **kw: {
            'id': id_,
            'text': f'Rule {id_}',
            'severity': severity,
            'status': status,
            'quote': '',
            'reason': 'seen',
            'fix': '',
            **kw,
        }
        review = {
            **SKILL,
            'files': {'LICENSE.txt': 'MIT', 'agents/grader.md': '# Grader\n'},
            'verdict': 'revise',
            'intent': 'grade eval runs',
            'findings': [
                finding(
                    'rule:description-what-when',
                    'fail',
                    'required',
                    quote='Summarizes notes',
                    fix='Say when.',
                    source_url='https://example.com/skills',
                    source_title='Skills guide',
                ),
                finding('rule:name-gerund', 'fail', 'advice'),
                finding('rule:name-format', 'pass', 'required'),
            ],
            'usage': {'calls': 1},
        }
        w.worker = None  # the mocked run has finished
        w.on_finished({'ok': True, 'skillReview': review})
        view = w.skill_view
        self.assertIn('checked: revise', w.status.text())
        titles = [b.text() for b in view.findChildren(QToolButton)]
        self.assertTrue(any('Must fix · 1' in t for t in titles), titles)
        self.assertTrue(any('Advice · 2' in t for t in titles), titles)
        texts = ' '.join(label.text() for label in view.findChildren(QLabel))
        self.assertIn('Checked · 1 to fix, 2 advice', texts)  # the fixture's format warning is advice too
        self.assertIn('“Summarizes notes”', texts)
        self.assertIn('→ Say when.', texts)
        self.assertEqual(view.file_texts, {'agents/grader.md': '# Grader\n'}, 'files in any skill folder are kept')
        # A shipped file edited in the view is saved into that file in history, not into LICENSE.txt.
        grader = next(e for e in view.findChildren(PromptEdit) if e.accessibleName() == 'agents/grader.md')
        grader.setPlainText('# Grader v2\n')
        w.history.save_edits()
        saved = self.store.load()[-1]['payload']['files']
        self.assertEqual(saved, {'agents/grader.md': '# Grader v2\n'})
        # Check again sends the file as edited, on the surface the check used.
        view.editor.setPlainText(SKILL['skill'] + '\nMore.\n')
        with (
            patch.object(w.generator, 'request', return_value=({'provider': 'ollama', 'model': 'm'}, '')),
            patch('app.Worker') as worker,
        ):
            again = next(b for b in view.findChildren(QPushButton) if b.text() == 'Check again')
            again.click()
        sent = worker.call_args.args[0]['skillReview']
        self.assertTrue(sent['skill'].endswith('More.\n'))
        self.assertEqual(sent['surface'], SKILL.get('surface', 'portable'))
        self.assertEqual(sent['intent'], 'grade eval runs')
        # From history the check comes back in the Check task.
        w.surface_selector.set_task(WRITE_TASK)
        w._render_history_entry(self.store.load()[-1])
        self.assertEqual(w.surface_selector.task(), CHECK_TASK)
        self.assertTrue(any('Must fix' in b.text() for b in w.skill_view.findChildren(QToolButton)))

    def _show_review(self, **extra):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w.surface_selector.set_task(CHECK_TASK)
        review = {**SKILL, 'files': {}, 'verdict': 'accept', 'findings': [], 'intent': 'notes', **extra}
        w.on_finished({'ok': True, 'skillReview': review})
        return w

    def _link(self, text):
        return next(b for b in self.window.skill_view.findChildren(QPushButton) if b.text() == text)

    def test_requests_are_tried_against_the_description_and_the_result_is_kept(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        tests = {'trigger': ['here are my notes', 'recap the call'], 'skip': ['schedule a call']}
        w.on_finished({'ok': True, 'skill': {**SKILL, 'tests': tests}})
        view = w.skill_view
        view.editor.setPlainText(SKILL['skill'].replace('Summarizes', 'Condenses'))
        gen = ({'provider': 'ollama', 'model': 'm'}, '')
        with patch.object(w.generator, 'request', return_value=gen), patch('app.Worker') as worker:
            self._link('Check when it loads').click()
        sent = worker.call_args.args[0]['skillTriggers']
        self.assertIn('Condenses', sent['skill'], 'the SKILL.md as edited, so a changed description is what is tried')
        self.assertEqual((sent['trigger'], sent['skip']), (tests['trigger'], tests['skip']))
        run = lambda q, should, loaded, passed: {
            'query': q,
            'shouldTrigger': should,
            'loaded': loaded,
            'runs': 3,
            'passed': passed,
            'picks': [{'skill': 'spreadsheets', 'why': 'a table'}] * 3,
        }
        result = {
            'name': SKILL['name'],
            'others': ['pdf-forms', 'spreadsheets'],
            'failed': ['recap the call'],
            'runs': [run('here are my notes', True, 3, True), run('schedule a call', False, 2, False)],
            'summary': {'trigger': {'passed': 1, 'total': 1}, 'skip': {'passed': 0, 'total': 1}},
        }
        w.on_skill_triggers_finished({'ok': True, 'skillTriggers': {**result, 'usage': {'calls': 9}}})
        self.assertIn('1/1', w.status.text())
        titles = [b.text() for b in view.findChildren(QToolButton)]
        title = 'When it loads: 1 of 1 requests load it, 0 of 1 near misses leave it alone'
        self.assertIn(f'▸  {title}', titles)
        lines = [label.text() for label in view.findChildren(QLabel)]
        self.assertIn('✗  should not · loaded 2/3  schedule a call', lines)
        self.assertIn('?  no answer, not counted · recap the call', lines)
        self.assertTrue(any('among 2 other skills' in t for t in lines))
        self.assertEqual(self.store.load()[-1]['payload']['triggerRun'], result)
        w._render_history_entry(self.store.load()[-1])
        self.assertIn(f'▸  {title}', [b.text() for b in w.skill_view.findChildren(QToolButton)])

    def test_a_skill_without_trigger_requests_has_no_trigger_check(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        tasks = [{'prompt': 'Do it.', 'expected_output': '', 'expectations': ['Done']}]
        w.on_finished({'ok': True, 'skill': {**SKILL, 'tests': {'trigger': [], 'skip': [], 'tasks': tasks}}})
        texts = [b.text() for b in w.skill_view.findChildren(QPushButton)]
        self.assertNotIn('Check when it loads', texts)
        self.assertTrue(any(t.startswith('Run test tasks') for t in texts))

    def test_a_checked_skill_without_tests_gets_them_written_then_runs_them(self):
        w = self._show_review()
        gen = ({'provider': 'ollama', 'model': 'm'}, '')
        with patch.object(w.generator, 'request', return_value=gen), patch('app.Worker') as worker:
            self._link('Write test tasks for this skill').click()
        self.assertEqual(worker.call_args.args[0]['skillTests'], {'skill': SKILL['skill'], 'intent': 'notes'})
        w.worker = None
        tests = {
            'trigger': ['sum up'],
            'skip': ['calendar'],
            'tasks': [{'prompt': 'Summarize: Ann ships.', 'expected_output': '', 'expectations': ['Names Ann']}],
        }
        w.on_skill_tests_finished({'ok': True, 'skillTests': {**tests, 'usage': {'calls': 1}}})
        self.assertIn('1 test task written', w.status.text())
        self.assertEqual(self.store.load()[-1]['payload']['tests'], tests, 'saved with the check in history')
        titles = [b.text() for b in w.skill_view.findChildren(QToolButton)]
        self.assertTrue(any('1 test task (saved to evals/)' in t for t in titles), titles)
        with patch.object(w.generator, 'request', return_value=gen), patch('app.Worker') as worker:
            self._link('Run test tasks with and without the skill').click()
        self.assertEqual(worker.call_args.args[0]['skillEvals']['tasks'], tests['tasks'])
        w.worker = None
        summary = {'withSkill': {'passed': 1, 'total': 1}, 'withoutSkill': {'passed': 0, 'total': 1}}
        run = {'runs': [], 'summary': summary}
        w.on_skill_evals_finished({'ok': True, 'skillEvals': {**run, 'usage': {}}})
        self.assertIn('With the skill 1/1', w.status.text())
        with tempfile.TemporaryDirectory() as folder:
            with patch('ui.views.skill_view.QFileDialog.getExistingDirectory', return_value=folder):
                w.skill_view.save()
            self.assertTrue((Path(folder) / 'summarizing-notes' / 'evals' / 'evals.json').is_file())

    def test_a_check_puts_its_tests_above_the_file_and_one_quote_once(self):
        fail = lambda id_, quote: {
            'id': id_,
            'text': f'Rule {id_}',
            'severity': 'required',
            'status': 'fail',
            'quote': quote,
            'reason': 'seen',
            'fix': 'Fill it in.',
        }
        findings = [fail('a', '[INSERT HERE]'), fail('b', 'Summarizes notes'), fail('c', '[INSERT HERE]')]
        w = self._show_review(verdict='revise', findings=findings)
        view = w.skill_view
        layout = view.output_layout
        self.assertLess(layout.indexOf(view.tests_area), layout.indexOf(view.editor), 'not under a long file')
        must = next(d for d in view.findChildren(Disclosure) if 'Must fix' in d.button.text())
        lines = [label.text() for label in must.findChildren(QLabel)]
        self.assertEqual([line.split('<br>')[0] for line in lines], ['✗  Rule a', '✗  Rule c', '✗  Rule b'])
        self.assertIn('<i>the same words as above</i>', lines[1])
        self.assertEqual(sum('[INSERT HERE]' in line for line in lines), 1)
        w.mode_switch.set_mode(SKILL_MODE)
        w.on_finished({'ok': True, 'skill': {**SKILL, 'tests': {'trigger': ['sum up'], 'skip': []}}})
        view = w.skill_view
        self.assertGreater(
            view.output_layout.indexOf(view.tests_area), view.output_layout.indexOf(view.editor), 'a written one'
        )

    def test_a_checked_skill_with_evals_in_its_folder_runs_them_as_they_are(self):
        evals = json.dumps({'skill_name': 'x', 'evals': [{'id': 1, 'prompt': 'p', 'files': [], 'expectations': ['e']}]})
        tasks = [{'prompt': 'p', 'expected_output': '', 'expectations': ['e']}]
        w = self._show_review(
            files={'evals/evals.json': evals},
            tests={'trigger': [], 'skip': [], 'tasks': tasks, 'from': 'evals/evals.json'},
        )
        titles = [b.text() for b in w.skill_view.findChildren(QToolButton)]
        self.assertTrue(any('1 test task (from evals/evals.json)' in t for t in titles), titles)
        links = [b.text() for b in w.skill_view.findChildren(QPushButton)]
        self.assertNotIn('Write test tasks for this skill', links)
        with tempfile.TemporaryDirectory() as folder:
            with patch('ui.views.skill_view.QFileDialog.getExistingDirectory', return_value=folder):
                w.skill_view.save()
            saved = (Path(folder) / 'summarizing-notes' / 'evals' / 'evals.json').read_text()
        self.assertEqual(saved, evals, "the folder's own evals.json is saved as it was")

    def test_a_written_skill_without_tests_has_no_tests_area(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w.on_finished({'ok': True, 'skill': SKILL})
        links = [b.text() for b in w.skill_view.findChildren(QPushButton)]
        self.assertNotIn('Write test tasks for this skill', links)

    def test_fix_shows_a_diff_compares_old_and_new_and_applies_only_on_use_it(self):
        failing = {
            'id': 'rule:description-what-when',
            'text': 'Say when.',
            'severity': 'required',
            'status': 'fail',
            'quote': 'Summarizes notes.',
            'reason': 'no when',
            'fix': 'Add when.',
        }
        advice = {**failing, 'id': 'check:lean', 'text': 'Lean.', 'severity': 'advice', 'quote': '', 'fix': 'Cut.'}
        tasks = [{'prompt': 'p', 'expected_output': '', 'expectations': ['e']}]
        w = self._show_review(
            findings=[failing, advice], verdict='revise', tests={'trigger': [], 'skip': [], 'tasks': tasks}
        )
        gen = ({'provider': 'ollama', 'model': 'm'}, '')
        with patch.object(w.generator, 'request', return_value=gen), patch('app.Worker') as worker:
            self._link('Fix required').click()
        sent = worker.call_args.args[0]['skillFix']
        self.assertEqual(sent['skill'], SKILL['skill'])
        self.assertEqual(sent['intent'], 'notes')
        self.assertEqual(
            sent['problems'],
            [
                {
                    'id': 'rule:description-what-when',
                    'text': 'Say when.',
                    'quote': 'Summarizes notes.',
                    'fix': 'Add when.',
                }
            ],
        )
        with patch.object(w.generator, 'request', return_value=gen), patch('app.Worker') as worker:
            w.worker = None
            self._link('Fix all, advice too').click()
        texts = [p['text'] for p in worker.call_args.args[0]['skillFix']['problems']]
        self.assertEqual(texts, ['Say when.', 'Lean.', 'a warning'], 'advice and the format notes too')
        w.worker = None
        fixed = SKILL['skill'].replace('Use when notes are shared.', 'Use when the user shares meeting notes.')
        check = {'valid': True, 'errors': [], 'warnings': ['1 «INSERT HERE» placeholder to fill in.']}
        w.on_skill_fix_finished({'ok': True, 'skillFix': {'skill': fixed, 'check': check, 'changed': True}})
        self.assertIn('Fix proposed', w.status.text())
        titles = [b.text() for b in w.skill_view.findChildren(QToolButton)]
        self.assertTrue(any('Proposed fix · 1 line added, 1 removed' in t for t in titles), titles)
        labels = ' '.join(label.text() for label in w.skill_view.findChildren(QLabel))
        self.assertIn('INSERT HERE', labels)
        self.assertEqual(w.skill_view.editor.toPlainText(), SKILL['skill'], 'nothing changes before Use it')
        with patch.object(w.generator, 'request', return_value=gen), patch('app.Worker') as worker:
            self._link('Compare on the test tasks').click()
        sent = worker.call_args.args[0]['skillEvals']
        self.assertEqual((sent['skill'], sent['baseline'], sent['tasks']), (fixed, {'skill': SKILL['skill']}, tasks))
        w.worker = None
        summary = {'withSkill': {'passed': 1, 'total': 1}, 'withoutSkill': {'passed': 0, 'total': 1}}
        run = {'against': 'previous', 'runs': [], 'summary': summary}
        w.on_skill_evals_finished({'ok': True, 'skillEvals': run})
        self.assertIn('Fixed skill 1/1', w.status.text())
        self.assertNotIn('evalRun', self.store.load()[-1]['payload'], 'a comparison is not the skill run')
        titles = [b.text() for b in w.skill_view.findChildren(QToolButton)]
        self.assertTrue(any('with the fixed skill, 0 of 1 with the one before it' in t for t in titles), titles)
        self._link('Use it').click()
        self.assertEqual(w.skill_view.editor.toPlainText(), fixed)
        w.history.save_edits()
        self.assertEqual(self.store.load()[-1]['payload']['skill'], fixed, 'the applied fix is an edit in history')

    def test_a_clean_check_offers_no_fix(self):
        self._show_review(check={'valid': True, 'errors': [], 'warnings': []})
        links = [b.text() for b in self.window.skill_view.findChildren(QPushButton)]
        self.assertNotIn('Fix required', links)
        self.assertNotIn('Fix all, advice too', links)

    def test_check_task_without_a_skill_says_what_to_give(self):
        w = self.window
        w.mode_switch.set_mode(SKILL_MODE)
        w.surface_selector.set_task(CHECK_TASK)
        w.thoughts.setPlainText('a skill for notes')
        with patch('app.Worker') as worker:
            w.run_pipeline()
        worker.assert_not_called()
        self.assertIn('Paste a SKILL.md', w.status.text())
        w.surface_selector.set_task(WRITE_TASK)
        self.assertEqual(w.surface_selector.surface(), 'portable', 'writing has no file to read the surface from')
        self.assertTrue(w.run_button.text().startswith('Build skill'))


class SkillReviewRequestTest(unittest.TestCase):
    def test_a_pasted_skill_ships_the_attached_files(self):
        request, missing = skill_review_request(
            '---\nname: x\n---\nBody', [{'path': 'references/a.md', 'content': 'A'}], 'claudeCode'
        )
        self.assertEqual(missing, '')
        self.assertEqual(
            request, {'skill': '---\nname: x\n---\nBody', 'files': {'references/a.md': 'A'}, 'surface': 'claudeCode'}
        )

    def test_the_shallowest_attached_skill_is_checked_with_its_own_folder(self):
        files = [
            {'path': 'a/b/SKILL.md', 'content': 'deep'},
            {'path': 'a/SKILL.md', 'content': 'top'},
            {'path': 'a/references/r.md', 'content': 'R'},
            {'path': 'other/x.md', 'content': 'X'},
        ]
        request, _ = skill_review_request('', files, 'auto')
        self.assertEqual(request, {'skill': 'top', 'files': {'b/SKILL.md': 'deep', 'references/r.md': 'R'}})

    def test_no_skill_is_an_explained_miss(self):
        self.assertEqual(skill_review_request('just words', [], 'auto')[0], None)


if __name__ == '__main__':
    unittest.main()


class FixDiffTest(unittest.TestCase):
    def test_only_changed_lines_with_context_are_shown_and_counted(self):
        old = 'a\nb\nc\nd\ne\n'
        html, added, removed = fix_diff(old, old.replace('c', 'C <x>'))
        self.assertEqual((added, removed), (1, 1))
        self.assertIn('+C &lt;x&gt;', html)
        self.assertIn('-c', html)
        self.assertNotIn('\na\n', html, 'only one line of context')

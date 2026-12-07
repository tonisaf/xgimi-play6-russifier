import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from unittest.mock import Mock

import installer
from boot_common import validate_bundle
from device_profiles import boot_bundle, configure, load_manifest, runs_dir

BASE = Path(__file__).resolve().parent


class DeviceProfileTests(unittest.TestCase):
    def test_default_profile_is_the_existing_play6_manifest(self):
        self.assertEqual(load_manifest(BASE), json.loads((BASE/'manifest.json').read_text(encoding='utf-8')))
        self.assertEqual(runs_dir(BASE, load_manifest(BASE)), BASE/'runs')
        self.assertEqual(boot_bundle(BASE, load_manifest(BASE)), BASE/'boot-helper')

    def test_play5_has_its_own_hashes_paths_overlay_and_no_douban(self):
        play5, play6 = load_manifest(BASE, 'play5'), load_manifest(BASE)
        self.assertEqual(play5['product'], 'Product_emeisnow')
        self.assertIn('/v6.1.17:', play5['fingerprint'])
        self.assertTrue(play5['experimental'])
        self.assertEqual(play5['originals']['com.xgimi.xrmservice']['path'], '/system/app/XRMService/XRMService.apk')
        self.assertEqual(len(play5['resourceChecks']['com.xgimi.xrmservice']), 12)
        self.assertEqual(len(play6['resourceChecks']['com.xgimi.xrmservice']), 15)
        self.assertNotIn('com.xgimi.doubanfm', play5['originals'])
        self.assertNotIn('com.xgimi.doubanfm', play5['resourceChecks'])
        self.assertNotIn('douban-native.apk', play5['files'])
        self.assertNotIn('doubanfm.apk', play5['files'])
        self.assertNotIn('xrmservice.apk', play5['files'])
        self.assertIn('xrmservice-play5.apk', play5['files'])
        for item in play5['overlays'] + play5['runtimePatches']:
            self.assertIn(item['file'], play5['files'])
            self.assertIn(item['target'], play5['originals'])
            self.assertNotEqual(item['target'], 'com.xgimi.doubanfm')
        self.assertEqual(runs_dir(BASE, play5), BASE/'runs/play5')
        self.assertEqual(boot_bundle(BASE, play5), BASE/'boot-helper/play5')

    def test_model_option_does_not_consume_command_options(self):
        model, rest = configure(['update-boot', '--model', 'play5', '--device', '127.0.0.1:5555', '--skip-device-check'])
        self.assertEqual(model, 'play5')
        self.assertEqual(rest, ['update-boot', '--device', '127.0.0.1:5555', '--skip-device-check'])

    def test_launch_selects_profile_before_importing_installer(self):
        env = dict(os.environ, XGIMI_RUSSIFIER_MODEL='play6')
        process = subprocess.run([sys.executable, str(BASE/'launch.py'), 'check', '--model', 'play5', '--help'],
                                 capture_output=True, env=env)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn('XGIMI Play 5', process.stdout.decode('utf-8'))

    def test_another_models_boot_bundle_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'build-info.json').write_text(json.dumps({'model': 'play5'}))
            with self.assertRaisesRegex(RuntimeError, 'другой модели'):
                validate_bundle(root, root, load_manifest(BASE))
            (root/'build-info.json').write_text('{}')
            with self.assertRaisesRegex(RuntimeError, 'другой модели'):
                validate_bundle(root, root, load_manifest(BASE, 'play5'))

    def preflight_device(self, manifest, properties, logs, bad_apk=False):
        device = installer.Installer.__new__(installer.Installer)
        device.args = SimpleNamespace(skip_device_check=False)
        device.serial = '127.0.0.1:5555'
        device.logs = logs
        props = {'ro.build.fingerprint': properties['fingerprint'], 'ro.product.name': properties['product'],
                 'ro.product.device': properties['device'], 'ro.build.version.sdk': properties['sdk'],
                 'ro.serialno': 'TEST', 'persist.sys.locale': 'zh-CN'}
        paths = {v['path']: v['sha256'] for v in manifest['originals'].values()}
        def shell(command):
            if command.startswith('getprop '): return props[command[8:]]
            return ('0'*64 if bad_apk else paths[command.split(' ', 1)[1]]) + '  file.apk'
        device.shell = shell
        device.command = lambda *a, **k: SimpleNamespace(stdout='device', returncode=0)
        device.root = lambda *a: self.fail('Root must not be used before model/APK validation')
        return device

    def test_cross_model_installations_are_rejected_before_root(self):
        for selected, actual in (('play5', 'play6'), ('play6', 'play5')):
            manifest = load_manifest(BASE, selected)
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(installer, 'MANIFEST', manifest), \
                 patch.object(installer, 'sha', side_effect=lambda path: manifest['files'][path.name]):
                device = self.preflight_device(manifest, load_manifest(BASE, actual), Path(tmp))
                with self.assertRaisesRegex(RuntimeError, 'Неподдерживаемая'):
                    device.preflight(strict=False)

    def test_play5_rejects_changed_apks_even_with_matching_fingerprint(self):
        manifest = load_manifest(BASE, 'play5')
        with tempfile.TemporaryDirectory() as tmp, patch.object(installer, 'MANIFEST', manifest), \
             patch.object(installer, 'sha', side_effect=lambda path: manifest['files'][path.name]):
            device = self.preflight_device(manifest, manifest, Path(tmp), bad_apk=True)
            with self.assertRaisesRegex(RuntimeError, 'Системный APK отличается'):
                device.preflight(strict=False)

    def test_matching_play5_reaches_success_without_russian_locale(self):
        manifest = load_manifest(BASE, 'play5')
        with tempfile.TemporaryDirectory() as tmp, patch.object(installer, 'MANIFEST', manifest), \
             patch.object(installer, 'sha', side_effect=lambda path: manifest['files'][path.name]):
            device = self.preflight_device(manifest, manifest, Path(tmp))
            originals = manifest['originals']
            native = [installer.SETTINGS] + [item['target'] for item in manifest['runtimePatches']]
            device.root = lambda *a: '/system/bin/idmap2\n/system/bin/nsenter\n' + '\n'.join(
                originals[pkg]['sha256'] + '  ' + originals[pkg]['path'] for pkg in native)
            device.preflight(strict=False)
            self.assertEqual(device.props['ro.product.name'], 'Product_emeisnow')
            self.assertTrue((Path(tmp)/'preflight.json').is_file())

    def test_play5_does_not_restore_or_install_douban(self):
        with patch.object(installer, 'MANIFEST', load_manifest(BASE, 'play5')):
            device = SimpleNamespace(shell=lambda *a: self.fail('Douban must not be queried on Play 5'))
            installer.restore_speaker_package(device)

    def test_play5_first_install_checks_apks_before_preparing_language_or_beam(self):
        import preparation
        import beam_setup
        device = Mock()
        device.shell.return_value = ''
        device.preflight.side_effect = RuntimeError('Системный APK отличается')
        with patch.object(preparation, 'MANIFEST', load_manifest(BASE, 'play5')), \
             patch.object(preparation, 'Installer', return_value=device), patch.object(preparation, 'identity'), \
             patch.object(preparation, 'prepare') as prepare, patch.object(beam_setup, 'install_beam') as beam, \
             patch.object(sys, 'argv', ['launch.py', 'prepare-install', '--device', '127.0.0.1:5555', '--install-beam']):
            self.assertEqual(preparation.main(), 1)
            device.preflight.assert_called_once_with(strict=False)
            prepare.assert_not_called()
            beam.assert_not_called()

    def test_finish_setup_checks_selected_profile_before_reboot(self):
        import finish_setup
        import preparation
        device = Mock(serial='127.0.0.1:5555')
        with patch.object(finish_setup, 'Installer', return_value=device), \
             patch.object(preparation, 'identity', side_effect=RuntimeError('Неподдерживаемая модель')), \
             patch.object(finish_setup, 'finish') as finish, \
             patch.object(sys, 'argv', ['launch.py', '--device', '127.0.0.1:5555']):
            self.assertEqual(finish_setup.main(), 1)
            finish.assert_not_called()


if __name__ == '__main__':
    unittest.main()

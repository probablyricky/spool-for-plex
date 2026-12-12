import tempfile
import unittest
from pathlib import Path

from spool_for_plex.config import AccessController, load_config, save_config, write_private_text
from spool_for_plex.telegram import extract_interaction


class TelegramExtractionTests(unittest.TestCase):
    def test_extract_message(self):
        interaction = extract_interaction(
            {
                "update_id": 42,
                "message": {
                    "message_id": 7,
                    "text": "What am I watching?",
                    "from": {"id": 123, "first_name": "Alex", "username": "exampleuser"},
                    "chat": {"id": 456},
                },
            }
        )
        self.assertIsNotNone(interaction)
        self.assertEqual(interaction.update_id, 42)
        self.assertEqual(interaction.user_id, 123)
        self.assertEqual(interaction.chat_id, 456)
        self.assertEqual(interaction.text, "What am I watching?")

    def test_extract_callback(self):
        interaction = extract_interaction(
            {
                "update_id": 43,
                "callback_query": {
                    "id": "cbq",
                    "data": "recap",
                    "from": {"id": 123, "first_name": "Alex"},
                    "message": {"message_id": 8, "chat": {"id": 456}},
                },
            }
        )
        self.assertEqual(interaction.interaction_type, "callback_query")
        self.assertEqual(interaction.callback_data, "recap")


class AccessTests(unittest.TestCase):
    def test_pairing_requires_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config = load_config(config_path)
            access = AccessController(config_path, config)
            interaction = extract_interaction(
                {
                    "update_id": 1,
                    "message": {
                        "message_id": 1,
                        "text": "/start wrong",
                        "from": {"id": 123, "first_name": "Alex"},
                        "chat": {"id": 456},
                    },
                }
            )
            self.assertFalse(access.try_pair(interaction))
            interaction.text = f"/start {config['telegram_pairing_code']}"
            self.assertTrue(access.try_pair(interaction))
            self.assertTrue(access.is_owner(interaction))
            self.assertEqual(access.owner_chat_id, 456)
            reloaded = load_config(config_path)
            self.assertIsNone(reloaded["telegram_pairing_code"])


    def test_example_placeholders_are_replaced_with_random_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(
                '{"telegram_pairing_code":"generated-on-first-run","web_access_token":"generated-on-first-run"}',
                encoding="utf-8",
            )
            config = load_config(config_path)
            self.assertNotEqual(config["telegram_pairing_code"], "generated-on-first-run")
            self.assertNotEqual(config["web_access_token"], "generated-on-first-run")
            self.assertGreaterEqual(len(config["web_access_token"]), 20)


    def test_owner_identity_does_not_authorize_group_replies(self):
        interaction = extract_interaction(
            {
                "update_id": 2,
                "message": {
                    "message_id": 2,
                    "text": "recap",
                    "from": {"id": 123, "first_name": "Alex"},
                    "chat": {"id": -999},
                },
            }
        )
        access = AccessController(Path("unused.json"), {"telegram_owner_user_id": 123, "telegram_owner_chat_id": 456})
        self.assertFalse(access.is_owner(interaction))



    def test_new_config_directory_and_file_are_private(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            private_dir = Path(tmp) / "private"
            config_path = private_dir / "config.json"
            save_config(config_path, {"web_access_token": "fixture-token"})
            self.assertEqual(os.stat(private_dir).st_mode & 0o777, 0o700)
            self.assertEqual(os.stat(config_path).st_mode & 0o777, 0o600)



    def test_private_write_fails_closed_when_permissions_cannot_be_set(self):
        import os
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            real_fchmod = os.fchmod

            def rejecting_fchmod(fd, mode):
                raise OSError("chmod unsupported")

            with mock.patch("spool_for_plex.config.os.fchmod", rejecting_fchmod):
                with self.assertRaises(OSError):
                    save_config(target, {"web_access_token": "fixture-token"})
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(tmp).glob("config.json.*")), [])
            self.assertTrue(callable(real_fchmod))

    def test_private_write_replaces_an_existing_file_without_chmodding_it(self):
        import os
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "outbox.jsonl"
            target.write_text("old\n", encoding="utf-8")
            real_chmod = Path.chmod

            def rejecting_target_chmod(self, mode):
                if self == target:
                    raise OSError("cannot chmod existing file")
                return real_chmod(self, mode)

            with mock.patch.object(Path, "chmod", rejecting_target_chmod):
                write_private_text(target, "new\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "new\n")
            self.assertEqual(os.stat(target).st_mode & 0o777, 0o600)

    def test_private_write_uses_path_chmod_when_fchmod_is_unavailable(self):
        import os
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            real_chmod = os.chmod
            chmod_paths = []

            def watching_chmod(path, mode):
                chmod_paths.append(Path(path))
                return real_chmod(path, mode)

            with mock.patch("spool_for_plex.config._HAS_FCHMOD", False), mock.patch("spool_for_plex.config.os.chmod", watching_chmod):
                save_config(target, {"web_access_token": "fixture-token"})
            self.assertTrue(any(path.name.startswith("config.json.") for path in chmod_paths))
            self.assertEqual(os.stat(target).st_mode & 0o777, 0o600)

    def test_private_write_cleanup_does_not_close_reused_descriptors(self):
        import os
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            close_calls = []
            real_close = os.close

            def watching_close(fd):
                close_calls.append(fd)
                return real_close(fd)

            def failing_replace(source, target_path):
                raise OSError("replace failed")

            with mock.patch("spool_for_plex.config.os.close", watching_close), mock.patch("spool_for_plex.config.os.replace", failing_replace):
                with self.assertRaises(OSError):
                    save_config(target, {"web_access_token": "fixture-token"})
            self.assertEqual(close_calls, [])
            self.assertEqual(list(Path(tmp).glob("config.json.*")), [])


    def test_windows_private_write_applies_a_user_only_acl(self):
        import os
        from unittest import mock

        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[0] == "whoami":
                return mock.Mock(stdout=bytes([0xff]) + b'"S-1-9-9-user","S-1-5-21-123"\n')
            return mock.Mock(returncode=0)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            with mock.patch("spool_for_plex.config._HAS_FCHMOD", False), mock.patch("spool_for_plex.config._IS_WINDOWS", True), mock.patch("spool_for_plex.config.subprocess.run", fake_run):
                save_config(target, {"web_access_token": "fixture-token"})
            icacls = next(command for command in calls if command[0] == "icacls")
            self.assertIn("/inheritance:r", icacls)
            self.assertIn("*S-1-5-21-123:(F)", icacls)
            self.assertEqual(os.stat(target).st_mode & 0o777, 0o600)

if __name__ == "__main__":
    unittest.main()



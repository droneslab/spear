import importlib
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import psutil


ROOT_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "python"))

instance_module = importlib.import_module("spear.instance")


class FakeProcess:
    def __init__(self, statuses):
        self.pid = 4242
        self.statuses = list(statuses)
        self.last_status = self.statuses[-1] if self.statuses else None
        self.terminate_count = 0
        self.kill_count = 0

    def status(self):
        if self.statuses:
            value = self.statuses.pop(0)
            if isinstance(value, BaseException):
                raise value
            self.last_status = value
        if isinstance(self.last_status, BaseException):
            raise self.last_status
        return self.last_status

    def terminate(self):
        self.terminate_count += 1

    def kill(self):
        self.kill_count += 1


def make_instance(process, request_timeout=2.0, force_timeout=1.0):
    instance = instance_module.Instance.__new__(instance_module.Instance)
    instance._config = SimpleNamespace(SPEAR=SimpleNamespace(
        LAUNCH_MODE="game",
        INSTANCE=SimpleNamespace(
            REQUEST_EXIT_UNREAL_INSTANCE_SLEEP_TIME_SECONDS=1.0,
            REQUEST_EXIT_UNREAL_INSTANCE_TIMEOUT_SECONDS=request_timeout,
            FORCE_TERMINATE_UNREAL_INSTANCE_TIMEOUT_SECONDS=force_timeout)))
    instance._process = process
    instance.step = mock.Mock()
    instance.engine_globals_service = SimpleNamespace(request_exit=mock.Mock())
    instance._engine_service = SimpleNamespace(terminate=mock.Mock())
    return instance


class InstanceShutdownTests(unittest.TestCase):
    def test_constructor_reaps_owned_process_when_client_initialization_fails(self):
        config = SimpleNamespace(SPEAR=SimpleNamespace(
            LAUNCH_MODE="game", INSTANCE=SimpleNamespace(GAME_EXECUTABLE="fake-game")))

        def launch(instance):
            instance._process = FakeProcess(["sleeping"])

        with mock.patch.object(instance_module.spear, "__can_import_unreal__", False), \
                mock.patch.object(instance_module.spear, "__can_import_spear_ext__", True), \
                mock.patch.object(instance_module.Instance, "_request_launch_unreal_instance", launch), \
                mock.patch.object(instance_module.Instance, "_initialize_client",
                                  side_effect=RuntimeError("rpc unavailable")), \
                mock.patch.object(instance_module.Instance, "_terminate_client") as terminate_client, \
                mock.patch.object(instance_module.Instance, "_force_kill_unreal_instance") as force_kill:
            with self.assertRaisesRegex(RuntimeError, "rpc unavailable"):
                instance_module.Instance(config=config)

        terminate_client.assert_called_once_with(verbose=True, log_prefix="    ")
        force_kill.assert_called_once_with()

    def test_unsupported_external_python_fails_before_launch_or_client_retry(self):
        config = SimpleNamespace(SPEAR=SimpleNamespace(
            LAUNCH_MODE="editor",
            INSTANCE=SimpleNamespace()))

        with mock.patch.object(instance_module.spear, "__can_import_unreal__", False), \
                mock.patch.object(instance_module.spear, "__can_import_spear_ext__", False), \
                mock.patch.object(
                    instance_module.Instance, "_request_launch_unreal_instance") as launch, \
                mock.patch.object(instance_module.Instance, "_initialize_client") as initialize:
            with self.assertRaisesRegex(
                    RuntimeError, "neither the native spear_ext client nor Unreal's embedded"):
                instance_module.Instance(config=config)

        launch.assert_not_called()
        initialize.assert_not_called()

    def test_permanently_sleeping_owned_process_is_terminated_then_killed_after_deadlines(self):
        process = FakeProcess(["sleeping"])
        instance = make_instance(process)
        clock = [0.0]

        def sleep(duration):
            clock[0] += duration

        with mock.patch.object(instance_module.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(instance_module.time, "sleep", side_effect=sleep):
            instance._request_terminate_unreal_instance()

        self.assertEqual(process.terminate_count, 1)
        self.assertEqual(process.kill_count, 1)
        self.assertLessEqual(clock[0], 3.0)

    def test_already_exited_owned_process_needs_no_forced_signal(self):
        process = FakeProcess([psutil.NoSuchProcess(4242)])
        instance = make_instance(process)

        instance._request_terminate_unreal_instance()

        self.assertEqual(process.terminate_count, 0)
        self.assertEqual(process.kill_count, 0)

    def test_delayed_exit_completes_gracefully_before_deadline(self):
        process = FakeProcess(["sleeping", "sleeping", psutil.NoSuchProcess(4242)])
        instance = make_instance(process, request_timeout=5.0)
        clock = [0.0]

        def sleep(duration):
            clock[0] += duration

        with mock.patch.object(instance_module.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(instance_module.time, "sleep", side_effect=sleep):
            instance._request_terminate_unreal_instance()

        self.assertEqual(process.terminate_count, 0)
        self.assertEqual(process.kill_count, 0)

    def test_close_always_terminates_client_when_process_shutdown_raises(self):
        instance = instance_module.Instance.__new__(instance_module.Instance)
        instance._request_terminate_unreal_instance = mock.Mock(side_effect=RuntimeError("shutdown"))
        instance._terminate_client = mock.Mock()

        with self.assertRaisesRegex(RuntimeError, "shutdown"):
            instance.close()

        instance._terminate_client.assert_called_once_with(verbose=True, log_prefix="    ")


if __name__ == "__main__":
    unittest.main()

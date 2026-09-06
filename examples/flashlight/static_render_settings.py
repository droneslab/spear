"""Scoped integer renderer settings for a static sweep, never for live replay."""
import render_recorded_path as replay


class StaticRenderSettings:
    def __init__(self, instance, game, values):
        self.instance, self.game, self.values = instance, game, dict(values)
        self.previous, self.readbacks, self.pc = {}, {}, None

    def apply(self):
        if not self.values:
            return self.readbacks
        error = None
        with self.instance.begin_frame():
            try:
                self.pc = replay.flashlight_live.get_player_controller(self.game)
                # Resolve every old value before the first mutation.
                previous = {}
                for name in self.values:
                    read = replay.flashlight_live.try_read_console_variable_int(self.game, name)
                    if not read.get('readback_ok') or type(read.get('value')) is not int:
                        raise ValueError(f'Cannot snapshot static render setting: {name}')
                    previous[name] = read['value']
                self.previous = previous
                for name, value in self.values.items():
                    self.readbacks[name] = self._set(name, value)
            except BaseException as exc:
                error = exc
        with self.instance.end_frame(single_step=True):
            pass
        if error is not None:
            raise error
        return self.readbacks

    def _set(self, name, value):
        if not replay.flashlight_live.try_execute_console_command(
                game=self.game, player_controller=self.pc, command=f'{name} {value}'):
            raise ValueError(f'Cannot set static render setting: {name}')
        read = replay.flashlight_live.try_read_console_variable_int(self.game, name)
        if not read.get('readback_ok') or read.get('value') != value:
            raise ValueError(f'Static render setting did not verify: {name}')
        return read

    def restore(self):
        if not self.previous:
            return
        errors = []
        with self.instance.begin_frame():
            for name, value in self.previous.items():
                try:
                    self._set(name, value)
                except BaseException as exc:
                    errors.append(exc)
        with self.instance.end_frame(single_step=True):
            pass
        if errors:
            raise ValueError(f'Live render settings did not restore: {errors}')
        self.previous.clear()

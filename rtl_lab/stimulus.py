"""Tick-based input stimulus shared by the simulator and deterministic tests."""

from bisect import bisect_right
from collections import defaultdict
from itertools import accumulate
from random import Random


class Stimulus:
    def __init__(self, seed):
        self.seed = seed
        self.pending = {}
        self.periodic = {}
        self.starts = defaultdict(list)
        self.ends = defaultdict(list)
        self.overlays = {}
        self.baseline = {}
        self.overlay_output = {}
        self.event_order = 0

    def _replace_driver(self, name, command, start):
        self.periodic.pop(name, None)
        self.pending.pop(name, None)
        if command['op'] == 'set':
            self.pending[name] = command['value']
        elif command['op'] == 'periodic':
            self.periodic[name] = {**command, 'start': start}

    def command(self, command, tick):
        if command['op'] == 'schedule':
            self.event_order += 1
            self.starts[command['start']].append((self.event_order, command))
        else:
            self._replace_driver(command['name'], command, tick + 1)

    def _random_sampler(self, action, order):
        rng = Random(f'{self.seed}:{order}')
        if 'values' in action:
            values = action['values']
            if 'weights' in action:
                cumulative = list(accumulate(action['weights']))
                return lambda: values[bisect_right(cumulative, rng.randrange(cumulative[-1]))]
            return lambda: values[rng.randrange(len(values))]
        low, high, width = action['low'], action['high'], action['width']
        if width is None:
            return lambda: str(rng.randint(low, high))
        return lambda: format(rng.randint(low, high), f'0{width}b')

    @staticmethod
    def _value(command, tick):
        if command['op'] == 'random':
            return command['sample']()
        if command['op'] == 'set':
            return command['value']
        half = (tick - command['start']) // command['half']
        first, second = ('high', 'low') if command.get('high_first') else ('low', 'high')
        return command[second if half % 2 else first]

    def writes(self, tick, previous):
        # Start persistent periodic drives before sampling the baseline.
        for order, event in self.starts.pop(tick, ()):
            name = event['name']
            action = event['action']
            if event['end'] is None:
                self._replace_driver(name, action, tick)
                continue
            if name not in self.overlays:
                self.overlays[name] = {}
                self.baseline[name] = previous.get(name)
            drive = {**action, 'start': tick}
            if action['op'] == 'random':
                drive['sample'] = self._random_sampler(action, order)
            self.overlays[name][order] = drive
            self.ends[event['end'] + 1].append((name, order))

        writes = self.pending
        self.pending = {}
        for name, driver in self.periodic.items():
            if (tick - driver['start']) % driver['half'] == 0:
                writes[name] = self._value(driver, tick)

        for name, order in self.ends.pop(tick, ()):
            self.overlays[name].pop(order)

        for name, overlays in list(self.overlays.items()):
            if name in writes:
                self.baseline[name] = writes[name]
            if overlays:
                latest = max(overlays)
                for order, drive in overlays.items():
                    if order == latest:
                        value = self._value(drive, tick)
                    elif drive['op'] == 'random':
                        # Keep the sequence stable while another event masks this drive.
                        drive['sample']()
                if self.overlay_output.get(name) != (latest, value):
                    writes[name] = value
                    self.overlay_output[name] = (latest, value)
                else:
                    writes.pop(name, None)
            else:
                self.overlays.pop(name)
                self.overlay_output.pop(name, None)
                value = self.baseline.pop(name)
                if value is not None:
                    writes[name] = value

        return writes

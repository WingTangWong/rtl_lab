"""Command reference for the shell and startup options."""

HELP='''Type help COMMAND for syntax and examples, such as help run until,
help set event, help random, or help script.

Simulation (time is in ticks; set stages a write until the next tick):
  signals                         list ports, internals and unavailable declarations
  set NAME VALUE                  decimal, 0b binary, 0x hexadecimal, or X/Z logic
  bits NAME BITSTRING              explicit raw bit string
  get NAME                        current settled value
  run TICKS | step [TICKS]         advance simulation
  run until TICK|watch [NAME] [runout TICKS]
                                  advance to a checkpoint or watch hit
  runout [TICKS]                   show or set the run-until limit (default 5000)
  set event at TICK set SIGNAL VALUE for DURATION
  set event from START to END set SIGNAL VALUE
  set event at TICK periodic SIGNAL HALF HIGH LOW [for DURATION]
  set event from START to END periodic SIGNAL HALF HIGH LOW
  help random                     show random value sources for set event
  periodic NAME HALF [LOW HIGH]   drive low on next tick; toggle every HALF ticks
  stop NAME                       cancel periodic driver and pending write
  trigger add SIGNAL rise|fall|both log|pause [NAME]
  trigger status [NAME]           show trigger rules and which have fired
  trigger history [NAME]          show recorded trigger events
  trigger clear NAME              clear triggered status and keep waveform marks
  trigger remove NAME             disable a trigger and keep its waveform marks
  continue                        finish the remaining ticks of a paused run
  history                         recorded state-changing commands and cursor
  undo [N] | redo [N]              undo navigation or move by journal command
  # COMMENT                        add a comment to the run log
  seek INDEX [OFFSET]              move to command boundary or inside a run
  goto TICK | back [TICKS]         move by simulation time
  replay                          replay current prefix and compare trace
  rebuild [ROOT]                  reread source files and replay; report match
  save FILE.rtlrun                 portable run archive (sources + journal + trace)
  logs                            complete simulator/build logs
  native FILE.fst|vcd|ghw         replay and export raw simulator waveform
Waveform view (no impact on simulated state):
  view                            show selected waveforms
  watch NAME [NAME ...] | watch all | watch ports | watch visible [on|off|toggle]
  hierarchy [on|off|toggle|internals|fold INSTANCE]
                                  show modules, ports, and direct connections
  speed 1|2|4|8                   horizontal scroll multiplier
  scroll left|right [N]           move N scroll increments
  zoom in|out                      zoom time; magnify individual ticks as needed
  height N                         default waveform row height (1..8)
  height NAME N|default            override/reset a single signal row height
  format bin|hex|dec|signed|oct     default multi-bit value display format
  format NAME FORMAT|default      override/reset format for a single signal
  colors on|off|toggle             toggle waveform colors
  ruler on|off|toggle              show or hide the tick ruler and grid
  grid major|minor AUTO|OFF|TICKS   set a grid interval independently
  tail                             follow latest time
  select START END                mark inclusive time slice (ticks)
  export FILE.csv|json|vcd [START END [NAME ...]]
                                  default: selected interval and watched signals
  maximize [on|off|toggle]         expand the TUI command and log area
  help [COMMAND] | quit
TUI keys: F2/F3 scroll, F4/F5 zoom, F6 cycle speed, F7 follow, F8 help, F9 colors, F10 ruler, F11 hierarchy.
F12 expands/restores the command and log area. Ctrl-W cycles focus.
Focus the log and use Up/Down or Page Up/Page Down to read long output.
Focus a waveform signal row and press Enter for signal actions.

Startup scripts: rtl-lab load SOURCE --script FILE --tui
Use --script with load or restore. The UI opens when the script ends.
A script can save then quit. Use --batch to exit at end of file.
Enter help script for examples.
'''

STARTUP_HELP = """Startup scripts
  Use --script FILE with load or restore to execute one command per line.
  The REPL opens at the resulting tick. Add --tui for the full-screen UI.
  Include save FILE.rtlrun and then quit to save and exit, or use --batch
  to exit at the end of the script. In interactive mode, a pause trigger
  stops the script and opens the UI at the hit.

Examples
  rtl-lab load examples/counter/counter.sv --script warmup.commands --tui
  rtl-lab restore counter.rtlrun --script warmup.commands --tui
  rtl-lab load examples/counter/counter.sv --script examples/counter/warmup.commands --batch
In the REPL or TUI
  Enter 'help script' for startup behavior and 'help COMMAND' for examples.
  Enter 'help run until' for bounded runs or 'help set event' for scheduled
  input changes. See 'help random' for seeded random sources and weights.
  Enter 'help watch' to switch between a custom signal list and top-level ports.
  Press F12 in the TUI to expand or restore the command and log area."""

# Each entry supplies usage, behavior, and at least one runnable example.
TOPICS = {
    'signals': ('signals', 'List visible and unavailable signals, including their direction and whether they can be driven.',
                'signals', 'watch clk count'),
    'set': ('set NAME VALUE', 'Stage a write to a visible input or inout for the next tick. Values can be decimal, 0b binary, 0x hex, or logic strings. See help set event for future writes.',
            'set rst 1', 'set data 0x2A', 'run 1'),
    'set event': (
        'set event at TICK set NAME VALUE for DURATION\n'
        'set event from START to END set NAME VALUE\n'
        'set event at TICK periodic NAME HALF HIGH LOW [for DURATION]\n'
        'set event from START to END periodic NAME HALF HIGH LOW',
        'Schedule an input override at a future absolute tick. FROM and TO are inclusive. Finite events restore the underlying drive on the following tick. Scheduled periodic drives start at HIGH and switch after HALF ticks. AT without FOR starts an ongoing periodic drive. Use help random for seeded random value sources.',
        'set event at 1320 set rst_n 0 for 5',
        'set event from 1320 to 1324 set rst_n 0',
        'set event at 1400 periodic en_n 2 1 0',
        'set event from 1400 to 1409 periodic en_n 2 1 0',
        'set event at 1500 set rst_n RANDOM 0:30 1:70 for 100',
    ),
    'random': (
        'RANDOM VALUE [VALUE ...] | RANDOM VALUE:WEIGHT [VALUE:WEIGHT ...]\n'
        'RANDOM_VALUES INTEGER [INTEGER ...] | RANDOM_RANGES LOW HIGH',
        'Sample a new value each event tick using the project seed. Repeated values increase their odds. Explicit weights must be nonnegative, total at most 100, and contain a positive weight. Totals below 100 are scaled proportionally. Integer ranges include both endpoints. Named logic states such as X, Z, and U fill the bitfield and follow the simulator’s logic model.',
        'set event at 100 set en RANDOM 0 0 0 1 1 for 50',
        'set event at 100 set en RANDOM 0 1 X Z U for 50',
        'set event from 100 to 149 set en RANDOM 0:30 1:70',
        'set event at 100 set data RANDOM_VALUES 456 1241 9 33 for 50',
        'set event from 100 to 149 set data RANDOM_RANGES 120 990',
    ),
    'bits': ('bits NAME BITSTRING', 'Stage the exact logic bit string for a writable input. Match the signal width.',
             'bits data 00001010', 'bits bus 10XZ'),
    'get': ('get NAME', 'Read the latest settled value at the current simulation tick. Hierarchical names work for visible child signals.',
            'get count', 'get u_counter.count'),
    'run': ('run [TICKS]\nrun until TICK [runout TICKS]\nrun until watch [NAME] [runout TICKS]',
            'Advance the simulator by one tick by default. Pause triggers can interrupt the run. For bounded runs, see help run until.',
            'run 20', 'run until watch rollover'),
    'run until': (
        'run until TICK [runout TICKS]\nrun until watch [NAME] [runout TICKS]',
        'Advance to an absolute checkpoint or the next hit on an edge trigger, including a log-only trigger. Omit NAME to wait for any configured trigger. The default budget is 5000 ticks from the current cursor. A different pause trigger can interrupt first. Use continue to resume the original target within the remaining budget.',
        'run until 1320', 'run until 1320 runout 1000',
        'trigger add overflow rise log rollover', 'run until watch rollover runout 8000',
    ),
    'runout': ('runout [TICKS]', 'Show or set the default tick budget for run until. The initial limit is 5000. A run until command can override it for one run.',
               'runout', 'runout 8000', 'run until watch rollover runout 200'),
    'step': ('step [TICKS]', 'Advance one tick by default. Staged inputs take effect before the simulator settles.',
             'step', 'step 5'),
    'periodic': ('periodic NAME HALF [LOW HIGH]', 'Drive LOW next tick, then alternate every HALF ticks. LOW and HIGH default to 0 and 1. A set or stop on the same input cancels the drive.',
                 'periodic clk 5', 'periodic buzzer 20 0 1'),
    'stop': ('stop NAME', 'Cancel the ordinary periodic drive and any pending write on a signal. Its last driven value is held. A finite scheduled override follows its scheduled end.',
             'periodic clk 5', 'stop clk'),
    'trigger': ('trigger add SIGNAL rise|fall|both log|pause [NAME]\ntrigger status [NAME]\ntrigger history [NAME]\ntrigger clear NAME\ntrigger remove NAME',
                'Watch edges on a visible single-bit signal. Use log for waveform markers or pause to stop the run. Clearing the triggered status keeps event history and waveform marks.',
                'trigger add overflow rise pause overflow_break', 'trigger status overflow_break',
                'trigger history overflow_break', 'trigger clear overflow_break'),
    'continue': ('continue', 'Resume the remaining ticks of an interrupted run. For run until, keep the same target and remaining budget.',
                 'trigger add clk fall pause falling', 'run 100', 'continue'),
    'history': ('history', 'List the zero-based journal command indices and show the active cursor. Use those indices in seek.',
                'history', 'seek 6 2'),
    'undo': ('undo [N]', 'Reverse navigation first. With no pending navigation, step backward through the state-changing journal.',
             'goto 30', 'undo', 'undo 2'),
    'redo': ('redo [N]', 'Reapply undone navigation if available. Otherwise move forward one or more journal commands.',
             'undo', 'redo'),
    'seek': ('seek INDEX [OFFSET]', 'Replay INDEX whole journal commands. OFFSET enters the following run by that many ticks. Undo returns to the cursor before the seek.',
             'history', 'seek 6', 'seek 6 2'),
    'goto': ('goto TICK', 'Replay to an absolute tick within the journal. Undo returns to the prior cursor. Changing stimulus from an earlier tick archives the previous run.',
             'goto 30', 'undo'),
    'back': ('back [TICKS]', 'Rewind by a relative number of ticks, one by default. The earliest position is tick 0.',
             'back 5', 'undo'),
    'replay': ('replay', 'Rebuild the active simulation from the journal and verify its sampled waveform.',
               'replay'),
    'rebuild': ('rebuild [ROOT]', 'Reread original HDL files, replay the active journal prefix, and report whether the waveform changed. Supply a source root after restoring a bundle.',
                'rebuild', 'rebuild .'),
    'save': ('save FILE.rtlrun', 'Save the source snapshot, command journal, waveform, and view settings to a portable run bundle.',
             'save counter.rtlrun', 'quit'),
    'logs': ('logs', 'Show simulator diagnostics and timestamped audit notes, including archived branch paths. Start a command line with # to add a note.',
             '# baseline before the change', 'logs'),
    'native': ('native FILE.fst|vcd|ghw', 'Replay to export the simulator-native waveform. Use FST with Icarus or NVC, VCD with Verilator, and GHW with GHDL.',
               'native full.fst'),
    'view': ('view', 'Render the selected signals at the current waveform viewport.',
             'watch clk count', 'view'),
    'hierarchy': ('hierarchy [on|off|toggle|internals|fold INSTANCE]', 'Show module boxes, current pin values, and direct connections when available. F11 toggles the TUI view.',
                  'hierarchy', 'hierarchy fold u_counter', 'hierarchy internals'),
    'watch': ('watch NAME [NAME ...] | watch all | watch ports | watch visible [on|off|toggle]', 'Choose which signals appear in the waveform. Watch visible shows all available top-level inputs, outputs, and inouts while hiding internal signals and child-instance ports. Without an argument, it toggles that view. Watch visible off restores the prior selection. Watch all resets the selection and turns the filter off. Use trigger to define an edge watch for run until.',
              'watch q', 'watch visible on', 'watch visible off', 'watch all'),
    'speed': ('speed 1|2|4|8', 'Set the horizontal scroll multiplier. F6 cycles the choices in the TUI.',
              'speed 4', 'scroll left 2'),
    'scroll': ('scroll left|right [N]', 'Move the waveform viewport by N scroll increments. Use tail to follow the latest tick again.',
               'scroll left 5', 'tail'),
    'zoom': ('zoom in|out', 'Change the waveform time scale. F4 zooms in and F5 zooms out.',
             'zoom in', 'zoom out'),
    'height': ('height N\nheight NAME N|default', 'Set waveform row height from 1 to 8, globally or for a single signal.',
               'height 3', 'height clk 5', 'height clk default'),
    'format': ('format bin|hex|dec|signed|oct\nformat NAME FORMAT|default', 'Change bus labels and current values in the waveform and hierarchy.',
               'format hex', 'format count dec', 'format count default'),
    'colors': ('colors on|off|toggle', 'Show or hide waveform colors. F9 toggles them in the TUI.',
               'colors off', 'colors toggle'),
    'ruler': ('ruler on|off|toggle', 'Show or hide the tick ruler and grid. F10 toggles them in the TUI.',
              'ruler off', 'ruler toggle'),
    'grid': ('grid major|minor auto|off|TICKS', 'Configure the major or minor grid interval independently. The ruler must be on to see the grid.',
             'grid major 20', 'grid minor off'),
    'tail': ('tail', 'Return the waveform viewport to the latest tick and resume following it.',
             'scroll left 10', 'tail'),
    'select': ('select START END', 'Select an inclusive tick interval for sampled trace exports.',
               'select 10 40', 'export slice.csv'),
    'export': ('export FILE.csv|json|vcd [START END [NAME ...]]', 'Export the sampled trace. The default uses the selected time interval and watched signals.',
               'export trace.vcd', 'export count.csv 10 40 clk count'),
    'maximize': ('maximize [on|off|toggle]', 'Expand the TUI command and log area. With no argument, toggle. F12 does the same. Use Ctrl-W or Shift-Tab to focus the log, then use the arrow keys or Page Up and Page Down.',
                 'maximize', 'maximize on', 'maximize off'),
    'help': ('help [COMMAND]', 'List commands, or show usage and examples for one command or topic.',
             'help run until', 'help set event', 'help random', 'help script', 'help maximize'),
    'quit': ('quit', 'Close the current RTL Lab session. In a startup script, exit before opening the UI.',
             'save run.rtlrun', 'quit'),
}
COMMANDS = [name for name in TOPICS if ' ' not in name and name != 'random']
ALIASES = {
    'exit': 'quit', 'color': 'colors', 'set-periodic': 'periodic', 'event': 'set event',
    **{f'trigger {action}': 'trigger' for action in ('add', 'status', 'history', 'clear', 'remove')},
    'hierarchy fold': 'hierarchy',
    'set event random': 'random', 'random_values': 'random', 'random_ranges': 'random',
}


def command_help(words):
    if not words:
        return HELP
    topic = ' '.join(words).lower()
    if topic in ('script', 'batch', 'load', 'restore', '--script', '--batch'):
        return STARTUP_HELP
    if topic == '#':
        topic = 'logs'
    topic = ALIASES.get(topic, topic)
    if topic not in TOPICS:
        raise ValueError(f'No help for {topic!r}. Enter help for the command list.')
    usage, description, *examples = TOPICS[topic]
    return '\n'.join([*[f'  {line}' for line in usage.splitlines()], '', description,
                      '', 'Examples', *[f'  {line}' for line in examples]])

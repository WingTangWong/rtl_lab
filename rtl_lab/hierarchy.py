"""Terminal design view from compiler bindings and live simulator signal names."""

from collections import defaultdict
from itertools import zip_longest


def modules(top, design, signals, *, case_insensitive=False):
    items = {item['path']: dict(item) for item in design}
    items.setdefault('', {'path': '', 'type': top, 'ports': {}, 'bindings': {}})
    folded_paths = {path.casefold():path for path in items} if case_insensitive else {}
    for signal, meta in signals.items():
        path, _, name = signal.rpartition('.')
        # VHDL metadata and handle paths can use different identifier casing.
        key = folded_paths.get(path.casefold(), path)
        item = items.setdefault(key, {'path': key, 'ports': {}, 'bindings': {}})
        pin = next((port for port in item['ports'] if port.casefold() == name.casefold()), name) if case_insensitive else name
        item.setdefault('signals', {})[pin] = signal
        direction = meta.get('direction')
        if direction in ('input', 'output', 'inout'):
            item['ports'] = {**item['ports'], pin: direction}
        elif name not in item['ports'] and not (
            case_insensitive and any(port.casefold() == name.casefold() for port in item['ports'])
        ):
            item.setdefault('internals', []).append((name, meta))
    for path in tuple(items):
        while '.' in path:
            path = path.rpartition('.')[0]
            items.setdefault(path, {'path': path, 'ports': {}, 'bindings': {}})
    return items


def _under(path, parent):
    return bool(path) and (not parent or path.startswith(parent + '.'))


def _port_label(name, direction):
    active_low = name.casefold().endswith('_n') and direction in ('input', 'inout')
    return name + ('○' if active_low else '')


def render_hierarchy(top, sources, items, collapsed, internals, *, pin_value, row_modules=None):
    lines = []
    if row_modules is not None:
        row_modules.clear()

    def add(text, path=None):
        lines.append([('', text)])
        if row_modules is not None:
            row_modules.append(('module', path) if path is not None else None)

    def labeled_value(item, name, label):
        signal = item.get('signals', {}).get(name)
        value = pin_value(signal) if signal is not None else None
        return f'{label} = {value}' if value is not None else label

    add('Design hierarchy  |  Enter fold/unfold  |  F11 waveform')
    add('○ active-low by _n name  ▷○ inverter  ↔ bidirectional')
    add('Sources: ' + ', '.join(sources))
    visible = {path for path in items if not any(_under(path, parent) for parent in collapsed)}
    # Walk parents before their descendants even when a simulator discovers
    # handles before listing the enclosing instance.
    for path, item in sorted(items.items(), key=lambda entry: entry[0].split('.')):
        if path not in visible:
            continue
        indent = '  ' * (1 + path.count('.')) if path else ''
        title = path or top
        if path and item.get('type'):
            title += ' · ' + item['type']
        if item.get('file'):
            title += '  (' + item['file'] + ')'
        prefix = '▸' if path in collapsed else '▾'
        add(f'{indent}{prefix} {title}', path)
        if path in collapsed:
            continue
        left, right = [], []
        for name, direction in item['ports'].items():
            label = labeled_value(item, name, _port_label(name, direction))
            if direction == 'output':
                right.append('──▶ ' + label)
            else:
                arrow = '↔' if direction == 'inout' else '▶'
                left.append(f'{label} ──{arrow}')
        width = max(map(len, left), default=0)
        pad = indent + ' ' * (width + 1)
        interior = ' ' * 4
        add(pad + '┌' + '─' * len(interior) + '┐', path)
        for lport, rport in zip_longest(left or [''], right, fillvalue=''):
            add(f'{indent}{lport:>{width}} │{interior}│ {rport}'.rstrip(), path)
        add(pad + '└' + '─' * len(interior) + '┘', path)
        for expression in item.get('logic', []):
            add(indent + '  ' + expression, path)
        if internals and item.get('internals'):
            add(indent + '  Internals', path)
            for name, meta in item['internals']:
                width = meta.get('width')
                detail = f' [{width} bits]' if width else ''
                unavailable = '' if meta.get('visible') else ' (unavailable)'
                label = labeled_value(item, name, name + detail + unavailable)
                add(f'{indent}    {label}', path)

    connections = []
    children = defaultdict(list)
    for path, item in items.items():
        if path:
            children[path.rpartition('.')[0]].append((path, item))
    for parent, item in items.items():
        if parent not in visible or parent in collapsed:
            continue
        prefix = parent + '.' if parent else ''
        nets = defaultdict(lambda: {'from': [], 'to': [], 'both': []})

        def connect(endpoint, net, direction, module_boundary=False):
            if direction == 'inout':
                role = 'both'
            elif direction in ('input', 'output'):
                role = 'from' if (direction == 'input') == module_boundary else 'to'
            else:
                return
            nets[net][role].append(endpoint)

        for port, direction in item['ports'].items():
            connect((parent or top) + '.' + port, port, direction, module_boundary=True)
        for child, child_item in children[parent]:
            for port, direction in child_item['ports'].items():
                bindings = child_item['bindings']
                net = bindings.get(port, bindings.get(port.casefold()))
                if net is not None:
                    connect(child + '.' + port, net, direction)
        for net, endpoints in nets.items():
            drivers, loads, bidirectional = (endpoints[key] for key in ('from', 'to', 'both'))
            qualified = prefix + net
            if drivers and loads:
                connections.append(f"{', '.join(drivers)} ── {qualified} ──▶ {', '.join(loads)}")
            if bidirectional and len(drivers) + len(loads) + len(bidirectional) > 1:
                ends = ', '.join(drivers + loads + bidirectional)
                connections.append(f'{qualified} ↔ {ends}')
    if connections:
        add('')
        add('Connections')
        for connection in connections:
            add('  ' + connection)
    elif not collapsed:
        add('No direct port connections available from the compiler metadata.')
    return lines

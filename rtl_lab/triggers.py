"""Sampled edge matching shared by the simulator worker and journal replay."""

EDGES = {
    ('0', '1'): 'rise', ('0', 'H'): 'rise', ('L', '1'): 'rise', ('L', 'H'): 'rise',
    ('1', '0'): 'fall', ('1', 'L'): 'fall', ('H', '0'): 'fall', ('H', 'L'): 'fall',
}


def is_trigger_signal(meta):
    return meta.get('visible') and meta.get('kind') == 'logic' and meta.get('width') == 1


def matching_edges(rules, before, changes):
    for name, rule in rules.items():
        signal = rule['signal']
        if signal not in changes:
            continue
        edge = EDGES.get((before.get(signal), changes[signal]))
        if edge and rule['edge'] in (edge, 'both'):
            yield name, rule, edge

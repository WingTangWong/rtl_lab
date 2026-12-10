"""Display-only tests: no HDL toolchain needed."""
from dataclasses import asdict
import pytest
from prompt_toolkit.document import Document
from rtl_lab import Trace, Viewport
from rtl_lab.cli import WaveLexer, main, Console
from rtl_lab.wave import HIGH, LOW, HIGH_Z, UNKNOWN, BUS, format_value, plain_text
from test_core import session, stimulate


def trace():
    t=Trace({'clk':{'width':1,'kind':'logic'},'bus':{'width':4,'kind':'logic'},
             'z':{'width':1,'kind':'logic'},'x':{'width':1,'kind':'logic'}})
    t.append(0,{'clk':'0','bus':'0001','z':'Z','x':'X'})
    t.append(8,{'clk':'1','bus':'1111'})
    t.append(16,{'clk':'0','bus':'10XZ'})
    t.append(24,{})
    return t


def text(line): return ''.join(s for _,s in line)


def test_scalar_colors_and_height():
    v=Viewport(columns=25,row_height=3,follow=False,ruler=False)
    lines=v.render_lines(trace())
    assert text(lines[3]).startswith('─')
    top,mid,bot=lines[4:7]
    assert top[1]==('', ' ')
    assert bot[1]==(LOW,'─')
    assert top[10]==(HIGH,'─')
    assert all(row[9]==(HIGH,'│') for row in (top,mid,bot))
    assert mid[-1]==(LOW,'0')
    assert lines[11][1]==(HIGH_Z,'z')  # z, middle row
    assert lines[14][1]==(UNKNOWN,'x')
    assert any(style for line in v.render_lines(trace(),[]) for style,_ in line)  # legend styled
    v.colors=False
    assert all(not style for line in v.render_lines(trace()) for style,_ in line)


def test_bus_labels_and_formats():
    t=trace(); v=Viewport(columns=25,row_height=3,bus_format='hex',follow=False,ruler=False)
    lines=v.render_lines(t,['bus'])
    assert '0x1' in text(lines[5]) and '0xF' in text(lines[5])
    assert '10XZ' in text(lines[5])
    assert lines[5][-1]==(BUS,'10XZ')
    assert text(lines[4])[25:33]=='─'*8
    assert text(lines[6])[25:33]=='─'*8
    assert text(lines[5])[33]=='│'
    assert text(lines[5])[41]=='│'
    v.set_height(2,'bus'); assert len(v.render_lines(t,['bus']))==6
    assert '0x1' in text(v.render_lines(t,['bus'])[5])
    v.set_height('default','bus'); assert len(v.render_lines(t,['bus']))==7
    v.set_format('signed','bus'); assert '-1' in text(v.render_lines(t,['bus'])[5])
    v.set_format('default','bus'); assert '0xF' in v.render(t,['bus'])


def test_value_formatting():
    m={'width':8,'kind':'logic'}
    expected={'bin':'11111111','hex':'0xFF','dec':'255','signed':'-1','oct':'0o377'}
    for f,out in expected.items():
        assert format_value('11111111',m,f)==out
        assert format_value('10XXZZ01',m,f)=='10XXZZ01'
    assert format_value('-1',{'width':8,'kind':'integer'},'hex')=='0xFF'
    assert format_value('Z',{'width':1,'kind':'logic'},'dec')=='Z'
    assert format_value(None,m,'dec')=='hidden'


def test_dense_bus_zoom_and_ambiguous_buckets():
    t=Trace({'d':{'kind':'logic','width':8}})
    for i in range(8): t.append(i,{'d':format(i,'08b')})
    v=Viewport(columns=64,row_height=3,follow=False)
    assert '…' in v.render(t)
    for _ in range(4): v.zoom(-1,t.end)
    assert v.columns_per_tick==16
    v.scroll(-8,t.end)
    assert '00000001' in v.render(t)
    assert '00000010' in v.render(t)
    # Zoom out far enough to collapse distinct values into each character.
    v=Viewport(columns=8,ticks_per_column=4,row_height=3,follow=False,ruler=False)
    r=v.render_lines(t)
    assert text(r[5])[25:27]=='││'
    assert text(r[5])[27:33]==' '*6
    # Current value is independent of viewport time.
    v=Viewport(columns=8,columns_per_tick=8,follow=False)
    assert v.render_lines(t)[-1][-1]==(BUS,'00000111')


def test_lexer_keeps_plain_buffer_and_changes_styles():
    t=trace(); v=Viewport(columns=25,follow=False,ruler=False); lexer=WaveLexer()
    content=lexer.update(v.render_lines(t)); doc=Document(content)
    original=lexer.invalidation_hash()
    assert (LOW,'_') in lexer.lex_document(doc)(4)
    v.colors=False; content=lexer.update(v.render_lines(t)); doc=Document(content)
    assert lexer.invalidation_hash()!=original
    assert all(not style for style,_ in lexer.lex_document(doc)(4))
    assert '\x1b' not in content
    assert content==plain_text(v.render_lines(t))


def test_display_commands_save_and_offline_view(session,tmp_path,capsys):
    stimulate(session); c=Console(session); before=session.trace.as_dict(); journal=list(session.journal)
    c.execute('height 3'); c.execute('height clk 5'); c.execute('format hex'); c.execute('format count signed'); c.execute('colors off'); c.execute('zoom in'); c.execute('watch clk count')
    assert session.trace.as_dict()==before and session.journal==journal
    for command in ['height 9','height nope 3','format nonsense','colors maybe']:
        with pytest.raises((ValueError,KeyError)): c.execute(command)
    c.execute('height clk default'); assert 'clk' not in c.v.heights
    c.execute('height clk 5'); c.execute('save '+str(tmp_path/'display.rtlrun'))
    _,_,view=session.read_trace(tmp_path/'display.rtlrun')
    assert view['viewport']['heights']=={'clk':5}
    assert view['viewport']['formats']=={'count':'signed'}
    assert view['viewport']['columns_per_tick']==2
    assert view['viewport']['colors'] is False
    assert asdict(Viewport(**view['viewport']))==view['viewport']
    assert main(['view',str(tmp_path/'display.rtlrun'),'--columns','32'])==0
    out=capsys.readouterr().out
    assert 'height 3' in out and 'colors off' in out and '2 columns/tick' in out
    assert 'count' in out and 'next_count' not in out
    assert main(['view',str(tmp_path/'display.rtlrun'),'--start','0','--zoom','2','--colors','on'])==0
    assert '2 ticks/column' in capsys.readouterr().out


def test_ruler_grid_tracks_waveform_columns():
    t = trace()
    v = Viewport(start=3, columns=8, ticks_per_column=2, follow=False,
                 ruler=True, major_grid=8, minor_grid=4, row_height=3)
    signals = []
    rows = v.render_lines(t, ['clk', 'bus'], row_signals=signals)
    assert signals == [None] * 6 + ['clk'] * 3 + ['bus'] * 3
    for row in rows[6:]:
        # Columns cover 3–4, 5–6, 7–8, and so on. Tick 8 is also a
        # minor boundary, but the major marker takes precedence.
        assert ['bg:' in style for style, _ in row[1:6]] == [True, False, True, False, True]
        assert row[1][0] != row[3][0]
    assert rows[6][3][1] == '│'
    assert 'bg:' in rows[6][5][0] and HIGH in rows[6][5][0]

    v.major_grid = 0
    minor_only = v.render_lines(t, ['clk'])[6]
    assert minor_only[1][0] in minor_only[3][0]
    v.major_grid, v.minor_grid = 8, 0
    assert 'bg:' not in v.render_lines(t, ['clk'])[6][1][0]
    v.major_grid = 0
    assert all('bg:' not in style for row in v.render_lines(t, ['clk']) for style, _ in row)
    assert text(v.render_lines(t, ['clk'])[3]).startswith('TICK')

    v.start, v.ticks_per_column, v.columns_per_tick, v.major_grid = 7, 1, 3, 8
    magnified = v.render_lines(t, ['clk'])[6]
    assert ['bg:' in style for style, _ in magnified[1:9]] == [False] * 3 + [True] + [False] * 4


def test_ruler_settings_round_trip(session, tmp_path, capsys):
    c = Console(session)
    assert c.v.ruler and any(row.startswith('TICK ') for row in c.render().splitlines())
    c.execute('ruler toggle')
    assert not c.v.ruler
    c.execute('grid major off')
    c.execute('grid minor 4')
    with pytest.raises(ValueError):
        c.execute('grid minor -1')
    assert not session.journal
    path = tmp_path / 'ruler.rtlrun'
    c.execute(f'save {path}')
    _, _, settings = session.read_trace(path)
    restored = Viewport(**settings['viewport'])
    assert not restored.ruler and restored.major_grid == 0 and restored.minor_grid == 4
    assert main(['view', str(path)]) == 0
    assert 'TICK' not in capsys.readouterr().out
    c.execute('ruler toggle')
    c.execute(f'save {path}')
    assert main(['view', str(path)]) == 0
    assert 'TICK' in capsys.readouterr().out


def test_current_values_align_at_the_right_edge():
    t = Trace({
        'overflow': {'kind': 'logic', 'width': 1},
        'count': {'kind': 'logic', 'width': 4},
        'wide': {'kind': 'logic', 'width': 12},
    })
    t.append(0, {'overflow': '1', 'count': '0010', 'wide': '000000000101'})
    v = Viewport(columns=20, row_height=3, ruler=False)
    rows = v.render_lines(t)
    values = [text(rows[i]) for i in (5, 8, 11)]
    assert [row[47:] for row in values] == ['           1', '        0010', '000000000101']
    assert all(len(row) == len(text(rows[2])) for row in values)
    assert rows[5][-1] == (HIGH, '1')

    v.set_format('hex', 'wide')
    rows = v.render_lines(t)
    assert [text(rows[i])[47:] for i in (5, 8, 11)] == ['      1', '   0010', '  0x005']


def test_waveform_bus_labels_align_at_shared_transitions():
    t = Trace({
        'short': {'kind': 'logic', 'width': 4},
        'long': {'kind': 'logic', 'width': 5},
        'offset': {'kind': 'logic', 'width': 4},
    })
    t.append(0, {'short': '1000', 'long': '11000', 'offset': '1100'})
    t.append(7, {'offset': '0011'})
    t.append(9, {'short': '0001', 'long': '10001'})
    t.append(19, {})
    v = Viewport(columns=20, follow=False, ruler=True, major_grid=4, minor_grid=0)
    v.set_height(3, 'long')
    rows = v.render_lines(t)
    short, long, offset = [text(rows[row])[25:45] for row in (6, 8, 10)]
    assert short.index('1000') == long.index('11000') + 1
    assert short.index('0001') == long.index('10001') + 1
    assert offset.index('0011') == 12  # Starts at a different tick and stays centered.
    assert rows[6][5] == (BUS + ' bg:#344053', '0')  # The ruler background survives.


def test_watch_visible_shows_all_available_top_level_ports(session, tmp_path, capsys):
    session.signals['unavailable_port'] = {'width': 1, 'kind': 'logic',
                                           'visible': False, 'direction': 'output'}
    session.signals['u_child.q'] = {'width': 1, 'kind': 'logic',
                                  'visible': True, 'direction': 'output'}
    console = Console(session)
    console.execute('watch visible')
    assert console.names() == ['clk', 'rst', 'en', 'count']
    console.execute('watch all')
    assert {'next_count', 'u_child.q'} <= set(console.names())

    console.execute('watch count')
    console.execute('watch visible')
    assert console.names() == ['clk', 'rst', 'en', 'count']

    path = tmp_path / 'visible.rtlrun'
    console.execute(f'save {path}')
    assert main(['view', str(path)]) == 0
    output = capsys.readouterr().out
    assert all(name in output for name in ('clk', 'rst', 'en', 'count'))
    assert all(name not in output for name in ('next_count', 'u_child.q', 'unavailable_port'))

    console.execute('watch visible off')
    assert console.names() == ['count']
    console.execute('watch visible')
    console.execute('watch u_child.q')
    assert console.names() == ['u_child.q']

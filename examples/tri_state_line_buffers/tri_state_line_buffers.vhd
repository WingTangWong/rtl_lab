library ieee;
use ieee.std_logic_1164.all;

entity tri_state_line_buffers is
    port (
        d, latch_en, oe                           : in std_logic;
        q_direct, q_tri, q_latched, q_latched_tri  : out std_logic
    );
end entity;

architecture rtl of tri_state_line_buffers is
begin
    process(all)
    begin
        if latch_en = '1' then q_latched <= d; end if;
    end process;

    q_direct <= d;
    q_tri <= d when oe = '1' else 'Z' when oe = '0' else 'X';
    q_latched_tri <= q_latched when oe = '1' else 'Z' when oe = '0' else 'X';
end architecture;

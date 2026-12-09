library ieee;
use ieee.std_logic_1164.all;

entity tick_tock is
    port (
        rst_n          : in std_logic;
        en_n           : in std_logic;
        q              : out std_logic;
        q_n            : out std_logic;
        count          : out std_logic_vector(7 downto 0);
        overflow       : out std_logic;
        overflow_count : out std_logic_vector(7 downto 0)
    );
end entity;

architecture rtl of tick_tock is
begin
    u_clock : entity work.tick_tock_clock
        port map (
            rst_n => rst_n,
            en_n  => en_n,
            q     => q,
            q_n   => q_n
        );

    u_counter : entity work.tick_tock_counter
        port map (
            clk      => q,
            rst_n    => rst_n,
            en_n     => en_n,
            count    => count,
            overflow => overflow
        );

    u_overflows : entity work.tick_tock_overflows
        port map (
            overflow       => overflow,
            rst_n          => rst_n,
            en_n           => en_n,
            overflow_count => overflow_count
        );
end architecture;

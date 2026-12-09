library ieee;
use ieee.std_logic_1164.all;

entity tick_tock_clock is
    port (
        rst_n : in std_logic;
        en_n  : in std_logic;
        q     : out std_logic;
        q_n   : out std_logic
    );
end entity;

architecture simulation of tick_tock_clock is
    -- Ten RTL Lab ticks at the default resolution of 1 ns per tick.
    constant half_period : time := 10 ns;
    signal phase : std_logic := '0';
begin
    q   <= phase;
    q_n <= not phase;

    process
    begin
        if rst_n = '0' then
            phase <= '0';
        end if;

        if rst_n = '1' and en_n = '0' then
            wait on rst_n, en_n for half_period;
            if rst_n = '1' and en_n = '0' then
                phase <= not phase;
            end if;
        else
            wait on rst_n, en_n;
        end if;
    end process;
end architecture;

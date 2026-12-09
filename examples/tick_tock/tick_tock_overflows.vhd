library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity tick_tock_overflows is
    port (
        overflow       : in std_logic;
        rst_n          : in std_logic;
        en_n           : in std_logic;
        overflow_count : out std_logic_vector(7 downto 0)
    );
end entity;

architecture rtl of tick_tock_overflows is
    signal value : unsigned(7 downto 0);
begin
    overflow_count <= std_logic_vector(value);

    process(overflow, rst_n)
    begin
        if rst_n = '0' then
            value <= (others => '0');
        elsif rising_edge(overflow) then
            if en_n = '0' then
                value <= value + 1;
            end if;
        end if;
    end process;
end architecture;

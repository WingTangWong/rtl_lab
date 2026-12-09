library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity tick_tock_counter is
    port (
        clk      : in std_logic;
        rst_n    : in std_logic;
        en_n     : in std_logic;
        count    : out std_logic_vector(7 downto 0);
        overflow : out std_logic
    );
end entity;

architecture rtl of tick_tock_counter is
    signal value : unsigned(7 downto 0);
    constant max_count : unsigned(7 downto 0) := (others => '1');
begin
    count <= std_logic_vector(value);

    process(clk, rst_n)
    begin
        if rst_n = '0' then
            value    <= (others => '0');
            overflow <= '0';
        elsif rising_edge(clk) then
            overflow <= '0';
            if en_n = '0' then
                value <= value + 1;
                if value = max_count then
                    overflow <= '1';
                end if;
            end if;
        end if;
    end process;
end architecture;

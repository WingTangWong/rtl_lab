library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
entity counter is
    port (clk, rst, en : in std_logic;
          count : out std_logic_vector(3 downto 0));
end entity;
architecture rtl of counter is
    signal q : unsigned(3 downto 0);
    signal next_count : unsigned(3 downto 0);
begin
    next_count <= q + 1;
    count <= std_logic_vector(q);
    process(clk) begin
        if rising_edge(clk) then
            if rst = '1' then q <= (others => '0');
            elsif en = '1' then q <= next_count;
            end if;
        end if;
    end process;
end architecture;

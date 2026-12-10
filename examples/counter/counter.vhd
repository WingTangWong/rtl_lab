library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity counter is
    port (
        clk      : in std_logic;
        rst      : in std_logic;
        en       : in std_logic;
        count    : out std_logic_vector(3 downto 0);
        overflow : out std_logic
    );
end entity;

architecture rtl of counter is
    signal q : unsigned(3 downto 0);
    signal next_count : unsigned(4 downto 0);
begin
    next_count <= resize(q, next_count'length) + 1;
    count <= std_logic_vector(q);

    process(clk)
    begin
        if rising_edge(clk) then
            overflow <= '0';
            if rst = '1' then
                q <= (others => '0');
            elsif en = '1' then
                q <= next_count(3 downto 0);
                overflow <= next_count(4);
            end if;
        end if;
    end process;
end architecture;

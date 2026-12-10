library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity mux_3_in_8_out is
    port (
        sel                 : in std_logic_vector(2 downto 0);
        data_in, latch_en   : in std_logic;
        y_direct, y_latched : out std_logic_vector(7 downto 0)
    );
end entity;

architecture rtl of mux_3_in_8_out is
begin
    y_direct <= (others => 'X') when is_x(sel) else
                std_logic_vector(shift_left(unsigned'("0000000" & data_in), to_integer(unsigned(sel))));

    process(all)
    begin
        if latch_en = '1' then y_latched <= y_direct; end if;
    end process;
end architecture;

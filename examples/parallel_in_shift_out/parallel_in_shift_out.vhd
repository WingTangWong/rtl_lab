library ieee;
use ieee.std_logic_1164.all;

entity parallel_in_shift_out is
    port (
        clk, rst, load, shift_en, latch_en : in std_logic;
        parallel_in                       : in std_logic_vector(7 downto 0);
        serial_out, latched_out            : out std_logic
    );
end entity;

architecture rtl of parallel_in_shift_out is
    signal shift_register : std_logic_vector(7 downto 0);
begin
    serial_out <= shift_register(7);

    process(clk)
    begin
        if rising_edge(clk) then
            if rst = '1' then
                shift_register <= (others => '0');
                latched_out <= '0';
            else
                if load = '1' then
                    shift_register <= parallel_in;
                elsif shift_en = '1' then
                    shift_register <= shift_register(6 downto 0) & '0';
                end if;
                if latch_en = '1' then latched_out <= shift_register(7); end if;
            end if;
        end if;
    end process;
end architecture;

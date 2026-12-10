library ieee;
use ieee.std_logic_1164.all;

entity shift_in_parallel_out is
    port (
        clk, rst, shift_en, serial_in, latch_en : in std_logic;
        parallel_out, latched_out              : out std_logic_vector(7 downto 0)
    );
end entity;

architecture rtl of shift_in_parallel_out is
begin
    process(clk)
    begin
        if rising_edge(clk) then
            if rst = '1' then
                parallel_out <= (others => '0');
                latched_out <= (others => '0');
            else
                if shift_en = '1' then
                    parallel_out <= parallel_out(6 downto 0) & serial_in;
                end if;
                if latch_en = '1' then latched_out <= parallel_out; end if;
            end if;
        end if;
    end process;
end architecture;

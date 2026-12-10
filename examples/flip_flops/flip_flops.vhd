library ieee;
use ieee.std_logic_1164.all;

entity flip_flops is
    port (
        clk, rst, s, r, gate, d, j, k, t : in std_logic;
        q_sr, q_sr_n, q_dl, q_dl_n       : out std_logic;
        q_d, q_d_n, q_da, q_da_n         : out std_logic;
        q_jk, q_jk_n, q_t, q_t_n         : out std_logic
    );
end entity;

architecture rtl of flip_flops is
begin
    -- Active-high SR latch. Mark the forbidden input combination unknown.
    process(all)
    begin
        case std_logic_vector'(s & r) is
            when "01" => q_sr <= '0';
            when "10" => q_sr <= '1';
            when "00" => null; -- Hold.
            when others => q_sr <= 'X';
        end case;
    end process;

    process(all)
    begin
        if gate = '1' then q_dl <= d; end if;
    end process;

    process(clk)
    begin
        if rising_edge(clk) then
            if rst = '1' then q_d <= '0';
            else q_d <= d;
            end if;
        end if;
    end process;

    process(clk, rst)
    begin
        if rst = '1' then q_da <= '0';
        elsif rising_edge(clk) then q_da <= d;
        end if;
    end process;

    process(clk, rst)
    begin
        if rst = '1' then
            q_jk <= '0';
        elsif rising_edge(clk) then
            case std_logic_vector'(j & k) is
                when "01" => q_jk <= '0';
                when "10" => q_jk <= '1';
                when "11" => q_jk <= not q_jk;
                when "00" => null; -- Hold.
                when others => q_jk <= 'X';
            end case;
        end if;
    end process;

    process(clk, rst)
    begin
        if rst = '1' then q_t <= '0';
        elsif rising_edge(clk) and t = '1' then q_t <= not q_t;
        end if;
    end process;

    q_sr_n <= not q_sr;
    q_dl_n <= not q_dl;
    q_d_n  <= not q_d;
    q_da_n <= not q_da;
    q_jk_n <= not q_jk;
    q_t_n  <= not q_t;
end architecture;

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity cnn_axis_adapter is
    port (
        aclk : in std_logic;
        aresetn : in std_logic;
        s_axis_dma_tdata : in std_logic_vector(31 downto 0);
        s_axis_dma_tkeep : in std_logic_vector(3 downto 0);
        s_axis_dma_tlast : in std_logic;
        s_axis_dma_tvalid : in std_logic;
        s_axis_dma_tready : out std_logic;
        m_axis_cnn_tdata : out std_logic_vector(15 downto 0);
        m_axis_cnn_tvalid : out std_logic;
        m_axis_cnn_tready : in std_logic;
        s_axis_cnn_tdata : in std_logic_vector(159 downto 0);
        s_axis_cnn_tvalid : in std_logic;
        s_axis_cnn_tready : out std_logic;
        m_axis_dma_tdata : out std_logic_vector(31 downto 0);
        m_axis_dma_tkeep : out std_logic_vector(3 downto 0);
        m_axis_dma_tlast : out std_logic;
        m_axis_dma_tvalid : out std_logic;
        m_axis_dma_tready : in std_logic;
        cnn_start : out std_logic
    );
    attribute X_INTERFACE_INFO : string;
    attribute X_INTERFACE_PARAMETER : string;
    attribute X_INTERFACE_INFO of aclk : signal is "xilinx.com:signal:clock:1.0 aclk CLK";
    attribute X_INTERFACE_INFO of aresetn : signal is "xilinx.com:signal:reset:1.0 aresetn RST";
    attribute X_INTERFACE_INFO of s_axis_dma_tdata : signal is "xilinx.com:interface:axis:1.0 S_AXIS_DMA TDATA";
    attribute X_INTERFACE_INFO of s_axis_dma_tkeep : signal is "xilinx.com:interface:axis:1.0 S_AXIS_DMA TKEEP";
    attribute X_INTERFACE_INFO of s_axis_dma_tlast : signal is "xilinx.com:interface:axis:1.0 S_AXIS_DMA TLAST";
    attribute X_INTERFACE_INFO of s_axis_dma_tvalid : signal is "xilinx.com:interface:axis:1.0 S_AXIS_DMA TVALID";
    attribute X_INTERFACE_INFO of s_axis_dma_tready : signal is "xilinx.com:interface:axis:1.0 S_AXIS_DMA TREADY";
    attribute X_INTERFACE_INFO of m_axis_cnn_tdata : signal is "xilinx.com:interface:axis:1.0 M_AXIS_CNN TDATA";
    attribute X_INTERFACE_INFO of m_axis_cnn_tvalid : signal is "xilinx.com:interface:axis:1.0 M_AXIS_CNN TVALID";
    attribute X_INTERFACE_INFO of m_axis_cnn_tready : signal is "xilinx.com:interface:axis:1.0 M_AXIS_CNN TREADY";
    attribute X_INTERFACE_INFO of s_axis_cnn_tdata : signal is "xilinx.com:interface:axis:1.0 S_AXIS_CNN TDATA";
    attribute X_INTERFACE_INFO of s_axis_cnn_tvalid : signal is "xilinx.com:interface:axis:1.0 S_AXIS_CNN TVALID";
    attribute X_INTERFACE_INFO of s_axis_cnn_tready : signal is "xilinx.com:interface:axis:1.0 S_AXIS_CNN TREADY";
    attribute X_INTERFACE_INFO of m_axis_dma_tdata : signal is "xilinx.com:interface:axis:1.0 M_AXIS_DMA TDATA";
    attribute X_INTERFACE_INFO of m_axis_dma_tkeep : signal is "xilinx.com:interface:axis:1.0 M_AXIS_DMA TKEEP";
    attribute X_INTERFACE_INFO of m_axis_dma_tlast : signal is "xilinx.com:interface:axis:1.0 M_AXIS_DMA TLAST";
    attribute X_INTERFACE_INFO of m_axis_dma_tvalid : signal is "xilinx.com:interface:axis:1.0 M_AXIS_DMA TVALID";
    attribute X_INTERFACE_INFO of m_axis_dma_tready : signal is "xilinx.com:interface:axis:1.0 M_AXIS_DMA TREADY";
    attribute X_INTERFACE_PARAMETER of aclk : signal is
        "XIL_INTERFACENAME aclk, ASSOCIATED_BUSIF S_AXIS_DMA:M_AXIS_CNN:S_AXIS_CNN:M_AXIS_DMA, ASSOCIATED_RESET aresetn, FREQ_HZ 50000000";
    attribute X_INTERFACE_PARAMETER of aresetn : signal is
        "XIL_INTERFACENAME aresetn, POLARITY ACTIVE_LOW";
end entity;

architecture rtl of cnn_axis_adapter is
    signal scores : std_logic_vector(159 downto 0) := (others => '0');
    signal score_index : natural range 0 to 9 := 0;
    signal busy : std_logic := '0';
begin
    -- One image = exactly 784 complete uint32 words. Input TLAST/TKEEP
    -- are unused. Low 16 bits hold raw ap_fixed<16,6>, not IEEE float.
    m_axis_cnn_tdata <= s_axis_dma_tdata(15 downto 0);
    m_axis_cnn_tvalid <= s_axis_dma_tvalid and aresetn;
    s_axis_dma_tready <= m_axis_cnn_tready and aresetn;
    cnn_start <= aresetn;

    s_axis_cnn_tready <= (not busy) and aresetn;
    m_axis_dma_tvalid <= busy and aresetn;
    m_axis_dma_tdata <= x"0000" & scores(15 downto 0);
    m_axis_dma_tkeep <= "1111";
    m_axis_dma_tlast <= '1' when busy = '1' and score_index = 9 else '0';

    process(aclk)
    begin
        if rising_edge(aclk) then
            if aresetn = '0' then
                scores <= (others => '0');
                score_index <= 0;
                busy <= '0';
            elsif s_axis_cnn_tvalid = '1' and busy = '0' then
                scores <= s_axis_cnn_tdata;
                score_index <= 0;
                busy <= '1';
            elsif busy = '1' and m_axis_dma_tready = '1' then
                if score_index = 9 then
                    busy <= '0';
                    score_index <= 0;
                else
                    scores <= x"0000" & scores(159 downto 16);
                    score_index <= score_index + 1;
                end if;
            end if;
        end if;
    end process;
end architecture;

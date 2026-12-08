# Parameters are prepended by rebuild_axilite.py. Original project is read-only.
open_project -read_only $original_xpr
save_project_as -exclude_run_results cnn_pynq_axilite $new_dir
# Reopen the NEW project writable, clearing locks inherited from the read-only source.
close_project
open_project [file join $new_dir cnn_pynq_axilite.xpr]
if {[file normalize [get_property DIRECTORY [current_project]]] eq [file normalize [file dirname $original_xpr]]} {
    error "Isolation failed: refusing to modify the original project."
}
set_property target_language VHDL [current_project]
set_property part xc7z020clg400-1 [current_project]
set bds [get_files -quiet */system.bd]
if {[llength $bds] != 1} { error "Expected one system.bd, got: $bds" }
set bd [lindex $bds 0]
set local_bd [file normalize [get_property NAME $bd]]
if {[string first [file normalize $new_dir] $local_bd] != 0} {
    error "BD still references original sources: $local_bd. Refusing to edit it."
}
open_bd_design $bd
foreach c {cnn_0 axi_dma_0 axi_smc cnn_axis_adapter_0 processing_system7_0 rst_ps7_0_50M} {
    if {[llength [get_bd_cells -quiet $c]] != 1} { error "Missing block: $c" }
}
if {[get_property CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ [get_bd_cells processing_system7_0]] != 50} {
    error "Expected 50 MHz on FCLK_CLK0."
}

# Pin all custom HDL to the new working directory (avoid a dependency on /mnt/c).
set previous_adapter_files [get_files -quiet *cnn_axis_adapter.v*]
if {[llength $previous_adapter_files]} { remove_files $previous_adapter_files }
add_files -norecurse $adapter_file
set_property file_type VHDL [get_files $adapter_file]
update_compile_order -fileset sources_1
# update_module_reference expects IP instances, not get_bd_cells objects.
set adapter_ips [get_ips -quiet *cnn_axis_adapter*]
if {[llength $adapter_ips] != 1} { error "Expected one adapter module IP, got: $adapter_ips" }
if {[catch {update_module_reference -verbose $adapter_ips} message options]} {
    puts stderr "ADAPTER_REFRESH_ERROR: $message"
    if {[dict exists $options -errorinfo]} { puts stderr [dict get $options -errorinfo] }
    return -options $options $message
}

# Add the newly exported 1.1 IP, keeping other user repositories.
set repos [get_property ip_repo_paths [current_project]]
set_property ip_repo_paths [linsert $repos 0 $cnn_ip_dir] [current_project]
update_ip_catalog -rebuild
set new_ip [get_ipdefs -all -quiet xilinx.com:hls:myproject:1.1]
if {[llength $new_ip] != 1} { error "New HLS IP version 1.1 not found: $new_ip" }

# Verify current streaming endpoints before replacing only the CNN cell.
proc check_existing_stream {a b} {
    set pa [get_bd_intf_pins -quiet $a]
    set pb [get_bd_intf_pins -quiet $b]
    if {[llength $pa] != 1 || [llength $pb] != 1} { error "Missing stream: $a / $b" }
    set na [get_bd_intf_nets -quiet -of_objects $pa]
    set nb [get_bd_intf_nets -quiet -of_objects $pb]
    if {[llength $na] != 1 || $na ne $nb} { error "Unexpected stream wiring: $a / $b" }
}
check_existing_stream cnn_axis_adapter_0/M_AXIS_CNN cnn_0/input_1
check_existing_stream cnn_0/layer15_out cnn_axis_adapter_0/S_AXIS_CNN
check_existing_stream axi_dma_0/M_AXIS_MM2S cnn_axis_adapter_0/S_AXIS_DMA
check_existing_stream cnn_axis_adapter_0/M_AXIS_DMA axi_dma_0/S_AXIS_S2MM

delete_bd_objs [get_bd_cells cnn_0]
create_bd_cell -type ip -vlnv xilinx.com:hls:myproject:1.1 cnn_0
if {[llength [get_bd_intf_pins -quiet cnn_0/s_axi_control]] != 1} {
    error "The new CNN has no s_axi_control."
}
connect_bd_intf_net [get_bd_intf_pins cnn_axis_adapter_0/M_AXIS_CNN] [get_bd_intf_pins cnn_0/input_1]
connect_bd_intf_net [get_bd_intf_pins cnn_0/layer15_out] [get_bd_intf_pins cnn_axis_adapter_0/S_AXIS_CNN]
connect_bd_net [get_bd_pins processing_system7_0/FCLK_CLK0] [get_bd_pins cnn_0/ap_clk]
connect_bd_net [get_bd_pins rst_ps7_0_50M/peripheral_aresetn] [get_bd_pins cnn_0/ap_rst_n]
# cnn_axis_adapter_0/cnn_start is now intentionally unconnected.
# No constant or external wire drives the CNN start: it is AXI-Lite register bit 0.

# A second SmartConnect master connects PS GP0 to the CNN registers.
set smc [get_bd_cells axi_smc]
set count [get_property CONFIG.NUM_MI $smc]
if {![string is integer -strict $count] || $count < 1} { error "Unexpected SmartConnect configuration." }
set free_index -1
for {set i 0} {$i < $count} {incr i} {
    set p [get_bd_intf_pins -quiet [format "axi_smc/M%02d_AXI" $i]]
    if {[llength $p] && ![llength [get_bd_intf_nets -quiet -of_objects $p]]} {
        set free_index $i
        break
    }
}
if {$free_index < 0} {
    set free_index $count
    set_property CONFIG.NUM_MI [expr {$count + 1}] $smc
}
connect_bd_intf_net \
    [get_bd_intf_pins [format "axi_smc/M%02d_AXI" $free_index]] \
    [get_bd_intf_pins cnn_0/s_axi_control]
assign_bd_address
validate_bd_design
save_bd_design
file mkdir $reports_dir
set address_report [open [file join $reports_dir addresses.txt] w]
foreach segment [get_bd_addr_segs -of_objects [get_bd_addr_spaces processing_system7_0/Data]] {
    puts $address_report "$segment OFFSET=[get_property OFFSET $segment] RANGE=[get_property RANGE $segment]"
}
close $address_report
write_bd_tcl -force [file join $reports_dir system_axilite.tcl]

# Generate a VHDL wrapper, without mixing old Verilog/VHDL wrapper tops.
set old_wrappers [get_files -quiet *system_wrapper.v*]
if {[llength $old_wrappers]} { remove_files $old_wrappers }
generate_target all $bd
make_wrapper -top -import -force $bd
set_property top system_wrapper [get_filesets sources_1]
update_compile_order -fileset sources_1
launch_runs synth_1 -jobs 2
wait_on_runs synth_1
if {![string match "*Complete*" [get_property STATUS [get_runs synth_1]]]} {
    error "Synthesis failed: [get_property STATUS [get_runs synth_1]]"
}
launch_runs impl_1 -to_step write_bitstream -jobs 2
wait_on_runs impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Implementation failed: [get_property STATUS [get_runs impl_1]]"
}
open_run impl_1
report_utilization -file [file join $reports_dir utilization.txt]
report_timing_summary -file [file join $reports_dir timing.txt]
report_drc -file [file join $reports_dir drc.txt]
set setup_paths [get_timing_paths -delay_type max -max_paths 1 -nworst 1]
set hold_paths [get_timing_paths -delay_type min -max_paths 1 -nworst 1]
if {![llength $setup_paths] || ![llength $hold_paths]} { error "No timing paths found; refusing to publish bitstream." }
if {[get_property SLACK $setup_paths] < 0 || [get_property SLACK $hold_paths] < 0} {
    error "Timing failed. See reports/timing.txt. Deployment package not published."
}
set bad_drc [get_drc_violations -quiet -filter {SEVERITY == Error}]
if {[llength $bad_drc]} { error "DRC errors remain: $bad_drc" }
set impl_dir [get_property DIRECTORY [get_runs impl_1]]
set generated_hwh [file join $new_dir cnn_pynq_axilite.gen sources_1 bd system hw_handoff system.hwh]
set bit [file join $impl_dir system_wrapper.bit]
if {![file exists $generated_hwh] || ![file exists $bit]} {
    error "Missing generated BIT/HWH: $bit / $generated_hwh"
}
file mkdir $result_dir
file copy $bit [file join $result_dir system.bit]
file copy $generated_hwh [file join $result_dir system.hwh]
close_project
puts "BUILD_COMPLETED: new CNN AXI-Lite and matched BIT/HWH exported."

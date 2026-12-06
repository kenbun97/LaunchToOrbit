
// ============================================================
// ui.ks
// AUTOPILOT GUI
// Target: KSP 1 / kOS 1.4
//
// This file provides:
//   UI_INIT()   - creates and displays the GUI
//   UI_UPDATE() - refreshes live telemetry
//
// The main autopilot loop must call UI_UPDATE().
// Button callbacks set request flags; the main program
// is responsible for acting on those requests.
// ============================================================


// ------------------------------------------------------------
// PLACEHOLDER CONFIGURATION VARIABLES
// Replace these with your mission configuration variables.
// ------------------------------------------------------------

SET ui_aggressiveness TO DEFAULTS["GRAVITY_TURN_AGGRESSIVENESS"].
SET ui_target_pe_text TO DEFAULTS["TARGET_PERIAPSIS"]:TOSTRING.
SET ui_target_ap_text TO DEFAULTS["TARGET_APOAPSIS"]:TOSTRING.
SET ui_target_inc_text TO DEFAULTS["TARGET_INCLINATION"]:TOSTRING.
SET ui_target_raan_text TO DEFAULTS["TARGET_RAAN"]:TOSTRING.
SET ui_target_argpe_text TO DEFAULTS["TARGET_ARG_OF_PERIAPSIS"]:TOSTRING.

SET ui_mission_locked TO FALSE.
SET ui_launch_requested TO FALSE.
SET ui_abort_requested TO FALSE.


// ------------------------------------------------------------
// PLACEHOLDER TELEMETRY VARIABLES
// Replace these with your actual telemetry variables.
// ------------------------------------------------------------

SET ui_body_name TO "Kerbin".
SET ui_status TO "AWAITING CONFIGURATION".

// ------------------------------------------------------------
// GUI OBJECT REFERENCES
// ------------------------------------------------------------

SET ui_gui TO GUI(620).


// ------------------------------------------------------------
// BUTTON CALLBACKS
// ------------------------------------------------------------

FUNCTION UI_LAUNCH {
    IF NOT ui_mission_locked {

        // Capture the text fields as strings.
        // Convert and validate them in the mission planner.

        SET ui_target_pe_text TO ui_pe_field:TEXT.
        SET ui_target_ap_text TO ui_ap_field:TEXT.
        SET ui_target_inc_text TO ui_inc_field:TEXT.
        SET ui_target_raan_text TO ui_raan_field:TEXT.
        SET ui_target_argpe_text TO ui_argpe_field:TEXT.
        SET ui_aggressiveness TO ui_aggressiveness_slider:VALUE.

        SET DEFAULTS["TARGET_PERIAPSIS"] TO ui_target_pe_text:TONUMBER().
        SET DEFAULTS["TARGET_APOAPSIS"] TO ui_target_ap_text:TONUMBER().
        SET DEFAULTS["TARGET_INCLINATION"] TO ui_target_inc_text:TONUMBER().
        SET DEFAULTS["TARGET_RAAN"] TO ui_target_raan_text:TONUMBER().
        SET DEFAULTS["TARGET_ARG_OF_PERIAPSIS"] TO ui_target_argpe_text:TONUMBER().
        SET DEFAULTS["GRAVITY_TURN_AGGRESSIVENESS"] TO ui_aggressiveness.

        SET ui_mission_locked TO TRUE.
        SET CONTROL_STATE["LAUNCH_REQUESTED"] TO TRUE.

        SET ui_status TO "LAUNCH REQUESTED".
        SET UI_LAUNCH_REQUEST TO TRUE.
    }
}

FUNCTION UI_ABORT {
    // Do not manipulate vessel controls here.
    // The main program handles the actual abort sequence.

    SET ui_abort_requested TO TRUE.
    SET ui_status TO "ABORT REQUESTED".
    ui_gui:HIDE().
}

FUNCTION UI_RESET {
    // Reset configuration lock only when the autopilot
    // is safely disengaged.

    IF NOT AUTOPILOT_ACTIVE {
        SET ui_mission_locked TO FALSE.
        SET ui_launch_requested TO FALSE.
        SET ui_status TO "AWAITING CONFIGURATION".
    }
}


// ------------------------------------------------------------
// GUI INITIALIZATION
// ------------------------------------------------------------

FUNCTION UI_INIT {

    // Main window.
    SET ui_gui TO GUI(620).

    // --------------------------------------------------------
    // HEADER
    // --------------------------------------------------------

    SET ui_header TO ui_gui:ADDVBOX().
    SET ui_title TO ui_header:ADDLABEL(
        "<b>AUTOPILOT - MISSION CONTROL</b>"
    ).

    SET ui_header_status TO ui_header:ADDLABEL(
        "SYSTEM: STANDBY"
    ).

    SET ui_body_label TO ui_header:ADDLABEL(
        "CELESTIAL BODY: " + ui_body_name
    ).

    // --------------------------------------------------------
    // MISSION CONFIGURATION
    // --------------------------------------------------------

    SET ui_config_box TO ui_gui:ADDVBOX().

    SET ui_config_title TO ui_config_box:ADDLABEL(
        "<b>MISSION CONFIGURATION</b>"
    ).

    // Periapsis and apoapsis.
    SET ui_orbit_row TO ui_config_box:ADDHBOX().

    SET ui_pe_label TO ui_orbit_row:ADDLABEL("Target PE (m):").
    SET ui_pe_field TO ui_orbit_row:ADDTEXTFIELD(
        ui_target_pe_text
    ).

    SET ui_pe_label TO ui_orbit_row:ADDLABEL("Target AP (m):").
    SET ui_ap_field TO ui_orbit_row:ADDTEXTFIELD(
        ui_target_ap_text
    ).

    // Inclination and RAAN.
    SET ui_plane_row TO ui_config_box:ADDHBOX().

    SET ui_pe_label TO ui_plane_row:ADDLABEL("Inclination (deg):").
    SET ui_inc_field TO ui_plane_row:ADDTEXTFIELD(
        ui_target_inc_text
    ).

    SET ui_pe_label TO ui_plane_row:ADDLABEL("RAAN (deg):").
    SET ui_raan_field TO ui_plane_row:ADDTEXTFIELD(
        ui_target_raan_text
    ).

    // Argument of periapsis.
    SET ui_argpe_row TO ui_config_box:ADDHBOX().

    SET ui_pe_label TO ui_argpe_row:ADDLABEL("Argument of periapsis (deg):").
    SET ui_argpe_field TO ui_argpe_row:ADDTEXTFIELD(
        ui_target_argpe_text
    ).

    // Gravity turn.
    SET ui_gt_title TO ui_config_box:ADDLABEL(
        "Gravity-turn aggressiveness (0 - 1)"
    ).

    SET ui_aggressiveness_slider TO
        ui_config_box:ADDHSLIDER(
            ui_aggressiveness,
            0,
            1
        ).

    SET ui_aggressiveness_label TO
        ui_config_box:ADDLABEL(
            "Aggressiveness: " + ROUND(ui_aggressiveness, 2)
        ).

    // Initial attitude convention.
    SET ui_initial_attitude_label TO
        ui_config_box:ADDLABEL(
            "Initial attitude: 1 deg from zenith"
        ).

    // Launch button.
    SET ui_launch_button TO
        ui_config_box:ADDBUTTON("INITIALIZE LAUNCH").

    SET ui_launch_button:ONCLICK TO UI_LAUNCH@.

    // Reset button.
    SET ui_reset_button TO
        ui_config_box:ADDBUTTON("RESET CONFIGURATION").

    SET ui_reset_button:ONCLICK TO UI_RESET@.

    // --------------------------------------------------------
    // PREFLIGHT STATUS
    // --------------------------------------------------------

    SET ui_preflight_box TO ui_gui:ADDVBOX().

    SET ui_preflight_title TO
        ui_preflight_box:ADDLABEL(
            "<b>PREFLIGHT STATUS</b>"
        ).

    SET ui_telemetry_label TO
        ui_preflight_box:ADDLABEL(
            "Telemetry: " + TELEMETRY_STATUS
        ).

    // --------------------------------------------------------
    // FLIGHT STATUS
    // --------------------------------------------------------

    SET ui_flight_box TO ui_gui:ADDVBOX().

    SET ui_flight_title TO
        ui_flight_box:ADDLABEL(
            "<b>FLIGHT STATUS</b>"
        ).

    SET ui_phase_label TO
        ui_flight_box:ADDLABEL(
            "Guidance phase: " + GUIDANCE_STATE
        ).

    SET ui_status_label TO
        ui_flight_box:ADDLABEL(
            "Status: " + ui_status
        ).

    SET ui_altitude_row TO ui_flight_box:ADDHBOX().

    SET ui_altitude_label TO
        ui_altitude_row:ADDLABEL("Altitude: 0 m").

    SET ui_vertical_speed_label TO
        ui_altitude_row:ADDLABEL("Vertical speed: 0 m/s").
    
    SET ui_waypoint_label TO
        ui_flight_box:ADDLABEL(
            "Waypoint: 0"
        ).

    // --------------------------------------------------------
    // ATTITUDE
    // --------------------------------------------------------

    SET ui_attitude_box TO ui_gui:ADDVBOX().

    SET ui_attitude_title TO
        ui_attitude_box:ADDLABEL(
            "<b>ATTITUDE AND GUIDANCE</b>"
        ).

    SET ui_heading_label TO
        ui_attitude_box:ADDLABEL(
            "Heading: Target 90 / Actual 90 deg"
        ).

    SET ui_pitch_label TO
        ui_attitude_box:ADDLABEL(
            "Pitch from zenith: Target 1 / Actual 1 deg"
        ).

    // --------------------------------------------------------
    // ORBITAL PARAMETERS
    // --------------------------------------------------------
    SET ui_orbit_and_propulsion_box TO ui_gui:ADDHBOX().
    SET ui_orbit_status_box TO ui_orbit_and_propulsion_box:ADDVBOX().

    SET ui_orbit_status_title TO
        ui_orbit_status_box:ADDLABEL(
            "<b>ORBITAL PARAMETERS</b>"
        ).

    SET ui_apoapsis_label TO
        ui_orbit_status_box:ADDLABEL(
            "Apoapsis: Current 0 / Target 0 m"
        ).

    SET ui_periapsis_label TO
        ui_orbit_status_box:ADDLABEL(
            "Periapsis: Current 0 / Target 0 m"
        ).

    SET ui_inclination_label TO
        ui_orbit_status_box:ADDLABEL(
            "Inclination: Current 0 / Target 0 deg"
        ).

    SET ui_raan_status_label TO
        ui_orbit_status_box:ADDLABEL(
            "RAAN: Current 0 / Target 0 deg"
        ).

    // --------------------------------------------------------
    // PROPULSION AND AERODYNAMICS
    // --------------------------------------------------------

    SET ui_vehicle_box TO ui_orbit_and_propulsion_box:ADDVBOX().

    SET ui_vehicle_title TO
        ui_vehicle_box:ADDLABEL(
            "<b>PROPULSION AND AERODYNAMICS</b>"
        ).

    SET throttle_thrust_box TO ui_vehicle_box:ADDHBOX().
    SET ui_throttle_label TO
        throttle_thrust_box:ADDLABEL("Throttle: 0%").

    SET ui_thrust_label TO
        throttle_thrust_box:ADDLABEL("Thrust: 0 kN").

    SET ui_mass_label TO
        ui_vehicle_box:ADDLABEL("Mass: 0 t").

    SET ui_q_label TO
        ui_vehicle_box:ADDLABEL("Dynamic pressure: 0 kPa").

    SET ui_stage_engine_box TO ui_vehicle_box:ADDHBOX().
    SET ui_stage_label TO
        ui_stage_engine_box:ADDLABEL("Stage: 0").

    SET ui_engine_label TO
        ui_stage_engine_box:ADDLABEL(
            "Engines: 0 | Flameouts: 0"
        ).

    // --------------------------------------------------------
    // ABORT CONTROL
    // --------------------------------------------------------

    SET ui_abort_box TO ui_gui:ADDVBOX().

    SET ui_abort_button TO
        ui_abort_box:ADDBUTTON(
            "<b>!!! ABORT AUTOPILOT !!!</b>"
        ).

    SET ui_abort_button:ONCLICK TO UI_ABORT@.

    // Display the window.
    ui_gui:SHOW().
}


// ------------------------------------------------------------
// LIVE UI UPDATE
// Call this function from the main autopilot loop.
// ------------------------------------------------------------

FUNCTION UI_UPDATE {
    // Header.
    SET ui_header_status:TEXT TO
        "SYSTEM: " + GUIDANCE_STATE.

    SET ui_body_label:TEXT TO
        "CELESTIAL BODY: " + SHIP:BODY:NAME.

    // Configuration display.
    SET ui_aggressiveness_label:TEXT TO
        "Aggressiveness: " +
        ROUND(ui_aggressiveness_slider:VALUE, 2).

    // Keep slider value synchronized with configuration.
    IF NOT ui_mission_locked {
        SET ui_aggressiveness TO
            ui_aggressiveness_slider:VALUE.
    }

    // Preflight.
    SET ui_telemetry_label:TEXT TO
        "Telemetry: " + TELEMETRY_STATUS.

    // Flight status.
    SET ui_phase_label:TEXT TO
        "Guidance phase: " + GUIDANCE_STATE.

    SET ui_status_label:TEXT TO
        "Status: " + ui_status.

    SET ui_altitude_label:TEXT TO
        "Altitude: " + ROUND(SHIP:ALTITUDE, 0):TOSTRING:PADLEFT(8) + " m".

    SET ui_vertical_speed_label:TEXT TO
        "Vertical speed: " +
        ROUND(SHIP:VERTICALSPEED, 1):TOSTRING:PADLEFT(8) + " m/s".

    SET ui_waypoint_label:TEXT TO
        "Waypoint: " + CURRENT_WAYPOINT_INDEX +
        " / " + TRAJECTORY_WAYPOINTS:LENGTH.

    // Attitude.
    SET ui_heading_label:TEXT TO
        "Heading: Target " +
        ROUND(TARGET_HEADING, 1):TOSTRING:PADLEFT(5) +
        " / Actual " +
        ROUND(MEASURED_HEADING,1):TOSTRING:PADLEFT(5) + " deg".

    SET ui_pitch_label:TEXT TO
        "Pitch from zenith: Target " +
        ROUND(TARGET_PITCH, 1) +
        " / Actual " +
        ROUND(MEASURED_PITCH, 1):TOSTRING:PADLEFT(5) + " deg".

    // Orbit.
    SET ui_apoapsis_label:TEXT TO
        "Apoapsis: Current " +
        ROUND(SHIP:OBT:APOAPSIS, 0) +
        " / Target " + ui_target_ap_text + " m".

    SET ui_periapsis_label:TEXT TO
        "Periapsis: Current " +
        ROUND(SHIP:OBT:PERIAPSIS, 0) +
        " / Target " + ui_target_pe_text + " m".

    SET ui_inclination_label:TEXT TO
        "Inclination: Current " +
        ROUND(ship:orbit:inclination, 2) +
        " / Target " + ui_target_inc_text + " deg".

    SET ui_raan_status_label:TEXT TO
        "RAAN: Current " +
        ROUND(SHIP:ORBIT:LAN, 2) +
        " / Target " + ui_target_raan_text + " deg".

    // Vehicle.
    SET ui_throttle_label:TEXT TO
        "Throttle: " + ROUND(throttle * 100, 1) + "%".

    SET ui_thrust_label:TEXT TO
        "Thrust: " + ROUND(MEASURED_THRUST, 1) + " kN".

    SET ui_mass_label:TEXT TO
        "Mass: " + ROUND(SHIP:MASS, 2) + " t".

    SET ui_q_label:TEXT TO
        "Dynamic pressure: " +
        ROUND(SHIP:Q, 2) + " kPa".

    SET ui_stage_label:TEXT TO
        "Stage: " + SHIP:STAGENUM.

    SET ui_engine_label:TEXT TO
        "Engines: " + STAGING_STATE["ACTIVE_ENGINES"]:LENGTH +
        " | Flameouts: " + STAGING_STATE["FLAMEOUT_CYCLES"].
}


// ------------------------------------------------------------
// INITIALIZE WINDOW
// ------------------------------------------------------------

UI_INIT().
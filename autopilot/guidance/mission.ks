GLOBAL CURRENT_WAYPOINT_INDEX IS 0.
GLOBAL TARGET_HEADING IS 0.
GLOBAL TARGET_PITCH IS 90.
GLOBAL TARGET_ROLL IS 270.
GLOBAL CORRECTION_BURN_COUNT IS 0.
GLOBAL APOAPSIS_CONTROL_STATE IS LEXICON(
    "COARSE_THROTTLE_APPLIED", FALSE,
    "FINE_THROTTLE_APPLIED", FALSE,
    "FINAL_COAST_APPLIED", FALSE,
    "ATMOSPHERE_EXITED", FALSE,
    "LAST_ALTITUDE", 0
).
GLOBAL ATMOSPHERE_EXIT_TIME IS 0.
GLOBAL GRAVITY_TURN_PROGRESS IS 0.

FUNCTION ExecuteVerticalAscent {
    SET TARGET_PITCH TO 90 - DEFAULTS["VERTICAL_ASCENT_PITCH"].
    SET TARGET_HEADING TO 90.
    SET TARGET_ROLL TO 270.
    
    SetThrottle(1.0).
    SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
}

FUNCTION ExecuteGravityTurn {
    IF CURRENT_WAYPOINT_INDEX = 0 {
        SET CURRENT_WAYPOINT_INDEX TO 1.
    }
    
    LOCAL alt_range IS MISSION_CONFIG["TARGET_APOAPSIS"] - MISSION_CONFIG["GRAVITY_TURN_START_ALTITUDE"].
    LOCAL current_alt IS SHIP:ALTITUDE - MISSION_CONFIG["GRAVITY_TURN_START_ALTITUDE"].
    SET GRAVITY_TURN_PROGRESS TO CURRENT(current_alt / alt_range, 0, 1).
    
    LOCAL pitch_at_start IS 90 - DEFAULTS["VERTICAL_ASCENT_PITCH"].
    LOCAL pitch_at_apoapsis IS 0.
    LOCAL smoothstep IS 10 * (GRAVITY_TURN_PROGRESS ^ 3) - 15 * (GRAVITY_TURN_PROGRESS ^ 4) + 6 * (GRAVITY_TURN_PROGRESS ^ 5).
    
    SET TARGET_PITCH TO pitch_at_start + (pitch_at_apoapsis - pitch_at_start) * smoothstep.
    SET TARGET_HEADING TO 90.
    SET TARGET_ROLL TO 270.
    
    SetThrottle(1.0).
    SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
}

FUNCTION ExecuteApoapsisTargeting {
    LOCAL target_apo IS MISSION_CONFIG["TARGET_APOAPSIS"].
    LOCAL current_apo IS SHIP:APOAPSIS.
    LOCAL apo_error IS target_apo - current_apo.
    LOCAL time_to_apo IS SHIP:ORBIT:ETA:APOAPSIS.
    
    IF apo_error <= 0 {
        SET APOAPSIS_CONTROL_STATE["FINAL_COAST_APPLIED"] TO TRUE.
        RampThrottle(0, DEFAULTS["MAIN_THROTTLE_RATE"]).
    } ELSE IF time_to_apo < 1.0 AND apo_error <= 500 {
        IF NOT APOAPSIS_CONTROL_STATE["FINE_THROTTLE_APPLIED"] {
            SET APOAPSIS_CONTROL_STATE["FINE_THROTTLE_APPLIED"] TO TRUE.
        }
        RampThrottle(0.01, DEFAULTS["MAIN_THROTTLE_RATE"]).
    } ELSE IF time_to_apo < 2.0 AND apo_error <= 2000 {
        IF NOT APOAPSIS_CONTROL_STATE["COARSE_THROTTLE_APPLIED"] {
            SET APOAPSIS_CONTROL_STATE["COARSE_THROTTLE_APPLIED"] TO TRUE.
        }
        RampThrottle(0.1, DEFAULTS["MAIN_THROTTLE_RATE"]).
    } ELSE {
        RampThrottle(1.0, DEFAULTS["MAIN_THROTTLE_RATE"]).
    }
    
    SET TARGET_PITCH TO 90 - VANG(SHIP:UP:VECTOR, SHIP:SRFPROGRADE:VECTOR).
    SET TARGET_HEADING TO 90.
    SET TARGET_ROLL TO 270.
    SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
}

FUNCTION ExecuteCoastToApoapsis {
    SetThrottle(0).
    
    LOCAL current_altitude IS SHIP:ALTITUDE.
    LOCAL atmosphere_height IS SHIP:BODY:ATM:HEIGHT.
    
    IF current_altitude > atmosphere_height AND NOT APOAPSIS_CONTROL_STATE["ATMOSPHERE_EXITED"] {
        SET APOAPSIS_CONTROL_STATE["ATMOSPHERE_EXITED"] TO TRUE.
        SET ATMOSPHERE_EXIT_TIME TO TIME:SECONDS.
    }
    
    IF APOAPSIS_CONTROL_STATE["ATMOSPHERE_EXITED"] {
        SET TARGET_PITCH TO 0.
        SET TARGET_HEADING TO 90.
        SET TARGET_ROLL TO 270.
        SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
        IF (ABS(TARGET_PITCH - MEASURED_PITCH) < 0.5) AND (ABS(TARGET_HEADING - MEASURED_HEADING) < 0.5) AND (ABS(TARGET_ROLL - MEASURED_ROLL) < 0.5) {
            IF(KUNIVERSE:TIMEWARP:RATE <> 5) {
                SET KUNIVERSE:TIMEWARP:RATE TO 5.
            }
        } ELSE {
            IF(KUNIVERSE:TIMEWARP:RATE <> 1) {
                SET KUNIVERSE:TIMEWARP:RATE TO 1.
            }
        }
    } ELSE {
        SET TARGET_PITCH TO 90 - VANG(SHIP:UP:VECTOR, SHIP:SRFPROGRADE:VECTOR).
        SET TARGET_HEADING TO 90.
        SET TARGET_ROLL TO 270.
        SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
        IF(KUNIVERSE:TIMEWARP:MAXRATE <> KUNIVERSE:TIMEWARP:RATE) {
            SET KUNIVERSE:TIMEWARP:RATE TO KUNIVERSE:TIMEWARP:MAXRATE.
        }
    }
}

GLOBAL insertion_throttle TO 1.0.
GLOBAL apoapsis_push_reached IS FALSE.
GLOBAL previous_time_to_apo IS 0.
GLOBAL previous_time_stamp IS 0.

FUNCTION ExecuteOrbitalInsertion {
    IF(KUNIVERSE:TIMEWARP:RATE <> 1) {
        SET KUNIVERSE:TIMEWARP:RATE TO 1.
    }
    
    LOCAL peri_error IS MISSION_CONFIG["TARGET_PERIAPSIS"] - SHIP:PERIAPSIS.
    
    LOCAL time_to_apo IS SHIP:OBT:ETA:APOAPSIS.
    LOCAL orbit_time IS SHIP:OBT:PERIOD.
    
    // Calculate signed time to apoapsis
    LOCAL signed_time_to_apo IS time_to_apo.
    IF time_to_apo > 0.5 * orbit_time {
        SET signed_time_to_apo TO time_to_apo - orbit_time.
    }
    
    LOCAL required_time IS EstimateCircularizationBurnTime(SHIP:APOAPSIS).
    LOCAL available_time IS stage_burn_time().
    PRINT required_time:TOSTRING + " " + available_time:TOSTRING.
    
    // Maintain horizontal attitude
    SET TARGET_PITCH TO 0.
    SET TARGET_HEADING TO 90.

    IF (required_time > available_time) {
        SET insertion_throttle TO 1.
    } ELSE IF (apoapsis_push_reached = FALSE) {
        // Burn until apoapsis gets farther away
        SET insertion_throttle TO 1.
        IF signed_time_to_apo < 50 {
            SET apoapsis_push_reached TO TRUE.
        }
    } ELSE {
        // Apoapsis-ahead-of-rocket tracking controller with derivative gain
        IF peri_error > DEFAULTS["PERIAPSIS_TOLERANCE"] {
            LOCAL target_lead_time IS 10.
            LOCAL lead_error IS signed_time_to_apo - target_lead_time.
            LOCAL controller_gain IS -0.03.
            LOCAL base_throttle IS 0.4.
            
            SET insertion_throttle TO base_throttle + (controller_gain * lead_error).
            
            // Derivative gain: if apoapsis approaching quickly, apply max throttle
            IF signed_time_to_apo < 20 AND previous_time_stamp <> 0 {
                LOCAL dt IS TIME:SECONDS - previous_time_stamp.
                LOCAL time_to_apo_rate IS (signed_time_to_apo - previous_time_to_apo) / dt.
                
                IF time_to_apo_rate < -0.8 {
                    SET insertion_throttle TO 1.0.
                } ELSE {
                    LOCAL derivative_gain IS -0.2.
                    LOCAL derivative_term IS derivative_gain * time_to_apo_rate.
                    SET insertion_throttle TO insertion_throttle + derivative_term.
                }
            }
            
            SET insertion_throttle TO MAX(0.0, MIN(1.0, insertion_throttle)).
            SET previous_time_to_apo TO signed_time_to_apo.
            SET previous_time_stamp TO TIME:SECONDS.
        } ELSE {
            SET insertion_throttle TO 0.
        }
    }
    SetThrottle(insertion_throttle).
    SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
}

FUNCTION ExecuteOrbitCorrection {
    LOCAL apo_error IS ABS(SHIP:APOAPSIS - MISSION_CONFIG["TARGET_APOAPSIS"]).
    LOCAL peri_error IS ABS(SHIP:PERIAPSIS - MISSION_CONFIG["TARGET_PERIAPSIS"]).
    LOCAL atmosphere_height IS SHIP:BODY:ATM:HEIGHT.
    
    IF APOAPSIS_CONTROL_STATE["ATMOSPHERE_EXITED"] AND SHIP:ALTITUDE > atmosphere_height {
        IF apo_error > DEFAULTS["APOAPSIS_TOLERANCE"] AND CORRECTION_BURN_COUNT < DEFAULTS["MAX_CORRECTION_BURNS"] {
            SET CORRECTION_BURN_COUNT TO CORRECTION_BURN_COUNT + 1.
            SetThrottle(0.1).
            SET TARGET_PITCH TO 0.
            SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
        } ELSE IF peri_error > DEFAULTS["PERIAPSIS_TOLERANCE"] AND CORRECTION_BURN_COUNT < DEFAULTS["MAX_CORRECTION_BURNS"] {
            SET CORRECTION_BURN_COUNT TO CORRECTION_BURN_COUNT + 1.
            SetThrottle(0.1).
            SET TARGET_PITCH TO 0.
            SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
        } ELSE {
            SetThrottle(0).
        }
    } ELSE {
        SetThrottle(0).
    }
}

FUNCTION ExecuteMissionComplete {
    SetThrottle(0).
    UNLOCK STEERING.
    UNLOCK THROTTLE.
    PRINT "Mission complete! Final orbit:".
    PRINT "  Apoapsis: " + ROUND(SHIP:APOAPSIS, 1) + " m".
    PRINT "  Periapsis: " + ROUND(SHIP:PERIAPSIS, 1) + " m".
    PRINT "  Inclination: " + ROUND(SHIP:ORBIT:INCLINATION, 2) + "°".
}

FUNCTION CURRENT {
    PARAMETER value, min_val, max_val.
    IF value < min_val {
        RETURN 0.
    }
    IF value > max_val {
        RETURN 1.
    }
    RETURN (value - min_val) / (max_val - min_val).
}

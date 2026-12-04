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
    "LAST_ALTITUDE", 0,
    "WARP_INITIATED", FALSE
).
GLOBAL ATMOSPHERE_EXIT_TIME IS 0.

// Tracks the optimized ascent trajectory loaded from the trajectory file.
// The waypoint index advances whenever the vehicle climbs above the altitude
// of the next waypoint, at which point that waypoint's pitch and throttle
// inputs are applied.
FUNCTION ExecuteGravityTurn {
    IF NOT TRAJECTORY_LOADED {
        ExecuteAbort("Ascent trajectory not loaded").
        RETURN.
    }

    AdvanceTrajectoryWaypoint(SHIP:ALTITUDE).

    LOCAL _waypoint IS GetCurrentWaypoint().

    // Trajectory pitch is measured above the horizon, matching HEADING().
    SET TARGET_PITCH TO _waypoint["PITCH"].
    SET TARGET_HEADING TO 90.
    SET TARGET_ROLL TO 270.

    // Dynamic-pressure throttle limiter, matching Rocket.apply_q_limit in the
    // optimizer. Whenever q exceeds q_limit the commanded throttle is scaled by
    // q_limit / q, the first-order correction that reduces thrust in proportion
    // to the overshoot instead of cutting it outright. throttle_floor bounds how
    // far the limiter may throttle down, and the limiter only ever reduces
    // throttle: a commanded zero stays zero and the floor never raises throttle
    // above what was commanded.
    LOCAL commanded_throttle IS _waypoint["THROTTLE"].
    LOCAL q_limit IS GetTrajectoryParameter("q_limit", 0).
    LOCAL throttle_floor IS GetTrajectoryParameter("throttle_floor", 0).

    IF q_limit > 0 AND commanded_throttle > 0 {
        // SHIP:Q is in atmospheres; convert to Pa to match the optimizer.
        LOCAL _q IS SHIP:Q * 101325.

        IF _q > q_limit {
            LOCAL limited IS commanded_throttle * (q_limit / _q).
            SET commanded_throttle TO MAX(limited, MIN(throttle_floor, commanded_throttle)).
        }
    }

    SetThrottle(commanded_throttle).
    SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
}

FUNCTION ExecuteApoapsisTargeting {
    LOCAL target_apo IS MISSION_CONFIG["TARGET_APOAPSIS"] - DEFAULTS["APOAPSIS_TOLERANCE"].
    LOCAL current_apo IS SHIP:APOAPSIS.
    LOCAL apo_error IS target_apo - current_apo.
    LOCAL time_to_apo IS SHIP:ORBIT:ETA:APOAPSIS.
    
    IF apo_error > 0 {
        SetThrottle(0.05).
    } ELSE {
        SetThrottle(0).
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
        IF (ABS(TARGET_PITCH - MEASURED_PITCH) < 0.5) AND (ABS(TARGET_HEADING - MEASURED_HEADING) < 0.5) {
            IF (KUNIVERSE:TIMEWARP:RATE = 1) AND (APOAPSIS_CONTROL_STATE["WARP_INITIATED"]=FALSE) {
                LOCAL time_to_apoapsis IS SHIP:ORBIT:ETA:APOAPSIS.
                IF time_to_apoapsis - 60 > 0 {
                    LOCAL warp_time IS TIME:SECONDS + time_to_apoapsis - 60.
                    WARPTO(warp_time).
                }
            } ELSE {
                SET APOAPSIS_CONTROL_STATE["WARP_INITIATED"] TO TRUE.
            }
        }
    } ELSE {
        SET TARGET_PITCH TO 90 - VANG(SHIP:UP:VECTOR, SHIP:SRFPROGRADE:VECTOR).
        SET TARGET_HEADING TO 90.
        SET TARGET_ROLL TO 270.
        SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
    }
}

GLOBAL insertion_throttle TO 1.0.
GLOBAL apoapsis_push_reached IS 0.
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
    LOCAL time_to_apo_rate IS 0.
    
    // Maintain horizontal attitude
    SET TARGET_PITCH TO 0.
    SET TARGET_HEADING TO 90.
    IF previous_time_stamp <> 0 {
        LOCAL dt IS TIME:SECONDS - previous_time_stamp.
        SET time_to_apo_rate TO (signed_time_to_apo - previous_time_to_apo) / dt.
    }
    SET previous_time_to_apo TO signed_time_to_apo.
    SET previous_time_stamp TO TIME:SECONDS.

    IF STAGING_EVENT {
        SET apoapsis_push_reached TO 0.
    }

    IF (required_time > available_time) {
        SET insertion_throttle TO 1.
    } ELSE IF (apoapsis_push_reached < 10) {
        // Burn until apoapsis gets farther away
        SET insertion_throttle TO 1.
        PRINT time_to_apo_rate.

        IF time_to_apo_rate > 0 {
            SET apoapsis_push_reached TO apoapsis_push_reached+1.
            PRINT "PUSH ACHIEVED".
        } ELSE {
            SET apoapsis_push_reached TO 0.
        }
    } ELSE {
        // Apoapsis-ahead-of-rocket tracking controller with derivative gain
        IF peri_error > DEFAULTS["PERIAPSIS_TOLERANCE"] {
            LOCAL target_lead_time IS 10.
            LOCAL lead_error IS signed_time_to_apo - target_lead_time.
            LOCAL controller_gain IS -0.03.
            LOCAL base_throttle IS 0.4.
            LOCAL derivative_term IS 0.
            
            // Derivative gain: if apoapsis approaching quickly, apply max throttle
            LOCAL peri_ratio IS SHIP:PERIAPSIS / MISSION_CONFIG["TARGET_PERIAPSIS"].
            IF (signed_time_to_apo < 20) AND previous_time_stamp <> 0 AND peri_ratio < 0.9 {
                SET derivative_term TO -0.6 * time_to_apo_rate.
            }
            
            SET insertion_throttle TO base_throttle + (controller_gain * lead_error) + derivative_term.
        } ELSE {
            SET insertion_throttle TO 0.
        }
    }
    SetThrottle(insertion_throttle).
    SetAttitudeTarget(TARGET_HEADING, TARGET_PITCH, TARGET_ROLL).
}


GLOBAL peri_correction IS FALSE.
GLOBAL apo_correction IS FALSE.

// Correction state machine
GLOBAL CORRECTION_PHASE IS "SELECT".
GLOBAL CORRECTION_KIND IS "".

// Selected correction information
GLOBAL CORRECTION_BURN_TIME IS 1.
GLOBAL CORRECTION_DV_SIGN IS 0.
GLOBAL CORRECTION_INITIAL_THROTTLE IS 0.1.

// Timing configuration
GLOBAL CORRECTION_WARP_RATE IS 50.
GLOBAL CORRECTION_WARP_MARGIN IS 60.
GLOBAL CORRECTION_MIN_BURN_TIME IS 1.
GLOBAL CORRECTION_WARP_INITIATED IS FALSE.

// =====================================================
// Calculate required delta-V for an apsis correction
// =====================================================

FUNCTION EstimateApsisCorrectionDeltaV {
    PARAMETER correction_kind.

    LOCAL mu IS SHIP:BODY:MU.
    LOCAL body_radius IS SHIP:BODY:RADIUS.

    LOCAL current_rp IS body_radius + SHIP:PERIAPSIS.
    LOCAL current_ra IS body_radius + SHIP:APOAPSIS.

    LOCAL current_a IS (current_rp + current_ra) / 2.

    LOCAL current_speed IS 0.
    LOCAL target_speed IS 0.

    IF correction_kind = "APO" {
        // Correct apoapsis by burning at periapsis.
        LOCAL target_ra IS body_radius + MISSION_CONFIG["TARGET_APOAPSIS"].
        SET current_speed TO SQRT(mu * (2 / current_rp - 1 / current_a)).
        SET target_speed TO SQRT(mu * (2 / current_rp - 2 / (current_rp + target_ra))).

    } ELSE IF correction_kind = "PERI" {
        // Correct periapsis by burning at apoapsis.

        LOCAL target_rp IS body_radius + MISSION_CONFIG["TARGET_PERIAPSIS"].

        SET current_speed TO SQRT(mu * (2 / current_ra - 1 / current_a)).
        SET target_speed TO SQRT(mu * (2 / current_ra - 2 / (current_ra + target_rp))).
    }
    RETURN target_speed - current_speed.
}

// =====================================================
// Estimate full-throttle burn duration
// =====================================================

FUNCTION EstimateCorrectionBurnTime {
    PARAMETER correction_kind.

    LOCAL required_dv IS ABS(EstimateApsisCorrectionDeltaV(correction_kind)).
    LOCAL acceleration IS SHIP:AVAILABLETHRUST / SHIP:MASS.
    IF acceleration <= 0 {
        RETURN 0.
    }
    RETURN required_dv / acceleration.
}

// =====================================================
// Return time to the selected burn apsis
// =====================================================

FUNCTION GetCorrectionETA {
    IF CORRECTION_KIND = "APO" {
        // Apoapsis correction occurs at periapsis.
        RETURN SHIP:OBT:ETA:PERIAPSIS.
    } ELSE {
        // Periapsis correction occurs at apoapsis.
        RETURN SHIP:OBT:ETA:APOAPSIS.
    }
}

// =====================================================
// Select the next correction burn
// =====================================================


FUNCTION SelectCorrectionBurn {

    LOCAL apo_error IS ABS(
        SHIP:APOAPSIS - MISSION_CONFIG["TARGET_APOAPSIS"]
    ).

    LOCAL peri_error IS ABS(
        SHIP:PERIAPSIS - MISSION_CONFIG["TARGET_PERIAPSIS"]
    ).

    LOCAL apo_needed IS (
        apo_error > DEFAULTS["APOAPSIS_TOLERANCE"]
        AND NOT apo_correction
    ).

    LOCAL peri_needed IS (
        peri_error > DEFAULTS["PERIAPSIS_TOLERANCE"]
        AND NOT peri_correction
    ).

    // ---------------------------------------------
    // Validate target orbit geometry
    // ---------------------------------------------

    IF MISSION_CONFIG["TARGET_PERIAPSIS"]
        > MISSION_CONFIG["TARGET_APOAPSIS"] {

        PRINT "ERROR: INVALID TARGET ORBIT".
        PRINT "TARGET PERIAPSIS MUST BE BELOW APOAPSIS".

        SET CORRECTION_PHASE TO "ERROR".
        RETURN.
    }

    // ---------------------------------------------
    // No corrections remaining
    // ---------------------------------------------

    IF NOT apo_needed AND NOT peri_needed {
        SET CORRECTION_PHASE TO "COMPLETE".
        RETURN.
    }

    // ---------------------------------------------
    // Correction ordering
    // ---------------------------------------------

    // If the current periapsis is above the target
    // apoapsis, lower the periapsis FIRST.
    //
    // Otherwise, an apoapsis correction at periapsis
    // can cause the current periapsis to become the
    // new apoapsis, preventing the desired correction.

    IF apo_needed AND
        SHIP:PERIAPSIS >= (MISSION_CONFIG["TARGET_APOAPSIS"] - DEFAULTS["APOAPSIS_TOLERANCE"]) {
        IF peri_needed {
            SET CORRECTION_KIND TO "PERI".
            PRINT "PERIAPSIS MUST BE LOWERED FIRST".
        } ELSE {
            PRINT "ERROR: APOAPSIS TARGET IS BELOW CURRENT PERIAPSIS".
            SET CORRECTION_PHASE TO "ERROR".
            RETURN.
        }
    } ELSE {
        // Normal closest-apsis selection.
        IF apo_needed AND peri_needed {
            IF SHIP:OBT:ETA:PERIAPSIS <= SHIP:OBT:ETA:APOAPSIS {
                SET CORRECTION_KIND TO "APO".
            } ELSE {
                SET CORRECTION_KIND TO "PERI".
            }

        } ELSE IF apo_needed {
            SET CORRECTION_KIND TO "APO".
        } ELSE {
            SET CORRECTION_KIND TO "PERI".
        }
    }

    // ---------------------------------------------
    // Calculate burn duration
    // ---------------------------------------------

    LOCAL full_burn_time IS
        EstimateCorrectionBurnTime(CORRECTION_KIND).

    IF full_burn_time <= 0 {
        PRINT "ERROR: INVALID CORRECTION BURN TIME".
        SET CORRECTION_PHASE TO "ERROR".
        RETURN.
    }

    SET CORRECTION_BURN_TIME TO MAX(CORRECTION_MIN_BURN_TIME, full_burn_time).

    SET CORRECTION_INITIAL_THROTTLE TO MAX(0.1, MIN(1, full_burn_time / CORRECTION_BURN_TIME)
    ).

    LOCAL required_dv IS EstimateApsisCorrectionDeltaV(CORRECTION_KIND).

    IF required_dv < 0 {
        SET CORRECTION_DV_SIGN TO -1.
    } ELSE {
        SET CORRECTION_DV_SIGN TO 1.
    }

    PRINT "SELECTED CORRECTION: " + CORRECTION_KIND.
    PRINT "ESTIMATED DV: " + ABS(required_dv):TOSTRING.
    PRINT "BURN TIME: " + CORRECTION_BURN_TIME:TOSTRING.

    SET CORRECTION_PHASE TO "WARP".
}


// =====================================================
// Main orbit correction controller
// =====================================================

FUNCTION ExecuteOrbitCorrection {

    LOCAL atmosphere_height IS SHIP:BODY:ATM:HEIGHT.

    // Do not correct inside the atmosphere.
    IF NOT APOAPSIS_CONTROL_STATE["ATMOSPHERE_EXITED"] OR SHIP:ALTITUDE <= atmosphere_height {
        SetThrottle(0).
        RETURN.
    }

    // ---------------------------------------------
    // SELECT
    // ---------------------------------------------

    IF CORRECTION_PHASE = "SELECT" {
        SetThrottle(0).
        SelectCorrectionBurn.
        RETURN.
    }

    // ---------------------------------------------
    // COMPLETE
    // ---------------------------------------------

    IF CORRECTION_PHASE = "COMPLETE" {
        SetThrottle(0).
        SET KUNIVERSE:TIMEWARP:RATE TO 1.
        PRINT "ORBIT CORRECTION COMPLETE".
        RETURN.
    }

    // ---------------------------------------------
    // WARP
    // ---------------------------------------------

    IF CORRECTION_PHASE = "WARP" {
        SetThrottle(0).
        LOCAL time_to_apsis IS GetCorrectionETA().

        // Begin alignment 60 seconds before burn start.
        LOCAL warp_threshold IS (0.5 * CORRECTION_BURN_TIME + CORRECTION_WARP_MARGIN).
        IF time_to_apsis > warp_threshold {
            // Warp to the point where alignment should begin.
            IF (KUNIVERSE:TIMEWARP:RATE = 1) AND (CORRECTION_WARP_INITIATED=FALSE) {
                LOCAL warp_time IS TIME:SECONDS + time_to_apsis - warp_threshold.
                WARPTO(warp_time).
            } ELSE {
                SET CORRECTION_WARP_INITIATED TO TRUE. 
            }
        } ELSE {
            SET CORRECTION_PHASE TO "ALIGN".
        }

        // ---------------------------------------------
        // ERROR
        // ---------------------------------------------
        IF CORRECTION_PHASE = "ERROR" {
           SetThrottle(0).
            SET KUNIVERSE:TIMEWARP:RATE TO 1.
            RETURN.
        }
    }

    // ---------------------------------------------
    // ALIGN
    // ---------------------------------------------

    IF CORRECTION_PHASE = "ALIGN" {

        SetThrottle(0).

        LOCAL current_apsis IS 0.
        LOCAL target_apsis IS 0.

        IF CORRECTION_KIND = "APO" {
            SET current_apsis TO SHIP:APOAPSIS.
            SET target_apsis TO MISSION_CONFIG["TARGET_APOAPSIS"].
        } ELSE {
            SET current_apsis TO SHIP:PERIAPSIS.
            SET target_apsis TO MISSION_CONFIG["TARGET_PERIAPSIS"].
        }

        // Retrograde if the current apsis is too high.
        IF current_apsis > target_apsis {
            SET TARGET_PITCH TO -180.
        } ELSE {
            SET TARGET_PITCH TO 0.
        }

        SET TARGET_HEADING TO 90.
        SET TARGET_ROLL TO 270.

        SetAttitudeTarget(TARGET_HEADING,TARGET_PITCH,TARGET_ROLL).

        // Center the burn on the selected apsis.
        IF GetCorrectionETA() <= 0.5 * CORRECTION_BURN_TIME {
            SET CORRECTION_PHASE TO "BURN".
        }

        RETURN.
    }

    // ---------------------------------------------
    // BURN
    // ---------------------------------------------

    IF CORRECTION_PHASE = "BURN" {

        SET KUNIVERSE:TIMEWARP:RATE TO 1.

        LOCAL current_apsis IS 0.
        LOCAL target_apsis IS 0.
        LOCAL apsis_tolerance IS 0.

        IF CORRECTION_KIND = "APO" {

            SET current_apsis TO SHIP:APOAPSIS.
            SET target_apsis TO MISSION_CONFIG["TARGET_APOAPSIS"].
            SET apsis_tolerance TO DEFAULTS["APOAPSIS_TOLERANCE"].

        } ELSE {

            SET current_apsis TO SHIP:PERIAPSIS.
            SET target_apsis TO MISSION_CONFIG["TARGET_PERIAPSIS"].
            SET apsis_tolerance TO DEFAULTS["PERIAPSIS_TOLERANCE"].
        }

        LOCAL apsis_error IS target_apsis - current_apsis.

        // Stop if target tolerance has been achieved.
        IF ABS(apsis_error) <= apsis_tolerance {

            SetThrottle(0).

            IF CORRECTION_KIND = "APO" {
                SET apo_correction TO TRUE.
            } ELSE {
                SET peri_correction TO TRUE.
            }

            PRINT CORRECTION_KIND + " CORRECTION COMPLETE".

            SET CORRECTION_PHASE TO "SELECT".
            RETURN.
        }

        // Recalculate the remaining required delta-V.
        LOCAL remaining_dv IS EstimateApsisCorrectionDeltaV(
            CORRECTION_KIND
        ).

        // Stop if the burn has crossed the required
        // velocity change. Do not reverse thrust.
        IF remaining_dv * CORRECTION_DV_SIGN <= 0 {

            SetThrottle(0).

            IF CORRECTION_KIND = "APO" {
                SET apo_correction TO TRUE.
            } ELSE {
                SET peri_correction TO TRUE.
            }

            PRINT "CORRECTION BURN LIMIT REACHED".

            SET CORRECTION_PHASE TO "SELECT".
            RETURN.
        }

        LOCAL acceleration IS SHIP:AVAILABLETHRUST / SHIP:MASS.

        IF acceleration <= 0 {
            SetThrottle(0).
            RETURN.
        }

        // -----------------------------------------
        // Throttle controller
        // -----------------------------------------

        LOCAL desired_throttle IS ABS(remaining_dv) / (acceleration * CORRECTION_MIN_BURN_TIME).

        SET desired_throttle TO MAX(0.1, MIN(1, desired_throttle)).

        // Maintain the initial throttle for the
        // first part of very short burns.
        IF ABS(remaining_dv) >= (
            acceleration * CORRECTION_MIN_BURN_TIME
        ) {
            SET desired_throttle TO MAX(desired_throttle, CORRECTION_INITIAL_THROTTLE).
        }

        // Reassert the desired attitude.
        SetAttitudeTarget(TARGET_HEADING,TARGET_PITCH,TARGET_ROLL).
        SetThrottle(desired_throttle).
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

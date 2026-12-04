GLOBAL TRAJECTORY_WAYPOINTS IS LIST().
GLOBAL TRAJECTORY_PARAMETERS IS LEXICON().
GLOBAL TRAJECTORY_METADATA IS LEXICON().
GLOBAL TRAJECTORY_LOADED IS FALSE.
GLOBAL THROTTLE_CUTOFF_ALTITUDE IS 0.

// Loads the optimized ascent trajectory produced by the offline optimizer.
// The file provides altitude-indexed pitch and throttle inputs plus the
// trajectory parameters used to generate them.
FUNCTION LoadTrajectory {
    LOCAL trajectory_path IS DEFAULTS["TRAJECTORY_FILE"].

    SET TRAJECTORY_WAYPOINTS TO LIST().
    SET TRAJECTORY_PARAMETERS TO LEXICON().
    SET TRAJECTORY_METADATA TO LEXICON().
    SET TRAJECTORY_LOADED TO FALSE.
    SET CURRENT_WAYPOINT_INDEX TO 0.

    IF NOT EXISTS(trajectory_path) {
        PRINT "ERROR: Trajectory file not found: " + trajectory_path.
        RETURN FALSE.
    }

    LOCAL trajectory_data IS READJSON(trajectory_path).

    IF trajectory_data:HASKEY("parameters") {
        SET TRAJECTORY_PARAMETERS TO trajectory_data["parameters"].
    }

    IF trajectory_data:HASKEY("metadata") {
        SET TRAJECTORY_METADATA TO trajectory_data["metadata"].
    }

    // Altitude at which the ascent burn ends and the coast phase begins.
    IF TRAJECTORY_PARAMETERS:HASKEY("throttle_cutoff_alt") {
        SET THROTTLE_CUTOFF_ALTITUDE TO TRAJECTORY_PARAMETERS["throttle_cutoff_alt"].
    } ELSE {
        SET THROTTLE_CUTOFF_ALTITUDE TO
            TRAJECTORY_WAYPOINTS[TRAJECTORY_WAYPOINTS:LENGTH - 1]["ALTITUDE"].
        PRINT "WARNING: throttle_cutoff_alt missing. Using final waypoint altitude.".
    }

    IF NOT trajectory_data:HASKEY("waypoints_throttle_input") {
        PRINT "ERROR: Trajectory file is missing waypoints_throttle_input.".
        RETURN FALSE.
    }

    FOR waypoint IN trajectory_data["waypoints_throttle_input"] {
        IF waypoint["altitude"] > THROTTLE_CUTOFF_ALTITUDE {
            BREAK.
        }
        TRAJECTORY_WAYPOINTS:ADD(LEXICON(
            "ALTITUDE", waypoint["altitude"],
            "PITCH", waypoint["pitch"],
            "THROTTLE", waypoint["throttle"]
        )).
    }

    IF TRAJECTORY_WAYPOINTS:LENGTH = 0 {
        PRINT "ERROR: Trajectory file contains no waypoints.".
        RETURN FALSE.
    }


    SET TRAJECTORY_LOADED TO TRUE.

    PRINT "Loaded " + TRAJECTORY_WAYPOINTS:LENGTH + " trajectory waypoints from " + trajectory_path.
    PRINT "Throttle cutoff altitude: " + ROUND(THROTTLE_CUTOFF_ALTITUDE, 1) + " m".

    RETURN TRUE.
}

// Steps the waypoint index forward while the vehicle has climbed above the
// altitude of the next waypoint. Inputs are applied as discrete steps rather
// than interpolated, so a new waypoint takes effect as soon as it is passed.
FUNCTION AdvanceTrajectoryWaypoint {
    PARAMETER current_altitude.

    IF NOT TRAJECTORY_LOADED {
        RETURN CURRENT_WAYPOINT_INDEX.
    }

    UNTIL CURRENT_WAYPOINT_INDEX >= TRAJECTORY_WAYPOINTS:LENGTH - 1 {
        IF current_altitude < TRAJECTORY_WAYPOINTS[CURRENT_WAYPOINT_INDEX + 1]["ALTITUDE"] {
            BREAK.
        }
        SET CURRENT_WAYPOINT_INDEX TO CURRENT_WAYPOINT_INDEX + 1.
    }

    RETURN CURRENT_WAYPOINT_INDEX.
}

FUNCTION GetCurrentWaypoint {
    IF CURRENT_WAYPOINT_INDEX >= TRAJECTORY_WAYPOINTS:LENGTH {
        RETURN TRAJECTORY_WAYPOINTS[TRAJECTORY_WAYPOINTS:LENGTH - 1].
    }
    RETURN TRAJECTORY_WAYPOINTS[CURRENT_WAYPOINT_INDEX].
}

FUNCTION GetNextWaypoint {
    IF CURRENT_WAYPOINT_INDEX + 1 < TRAJECTORY_WAYPOINTS:LENGTH {
        RETURN TRAJECTORY_WAYPOINTS[CURRENT_WAYPOINT_INDEX + 1].
    }
    RETURN TRAJECTORY_WAYPOINTS[TRAJECTORY_WAYPOINTS:LENGTH - 1].
}

FUNCTION GetTrajectoryParameter {
    PARAMETER key, fallback.

    IF TRAJECTORY_PARAMETERS:HASKEY(key) {
        RETURN TRAJECTORY_PARAMETERS[key].
    }
    RETURN fallback.
}

GLOBAL TELEMETRY_DATA IS LEXICON(
    "LAST_SAMPLE_TIME", 0,
    "SAMPLE_INTERVAL", 0.1
).

GLOBAL MEASURED_PITCH IS 0.
GLOBAL MEASURED_HEADING IS 0.
GLOBAL MEASURED_ROLL IS 0.
GLOBAL MEASURED_THRUST IS 0.

FUNCTION InitTelemetrySystem {
    SET TELEMETRY_DATA["SAMPLE_INTERVAL"] TO 1.0 / DEFAULTS["LOOP_FREQUENCY"].
    PRINT "Telemetry system initialized.".
}

FUNCTION CollectTelemetrySample {
    LOCAL current_time IS TIME:SECONDS.
    
    IF (current_time - TELEMETRY_DATA["LAST_SAMPLE_TIME"]) < TELEMETRY_DATA["SAMPLE_INTERVAL"] {
        RETURN FALSE.
    }
    
    SET TELEMETRY_DATA["LAST_SAMPLE_TIME"] TO current_time.
    LOCAL velocity_vector IS SHIP:VELOCITY:ORBIT.
    // Calculate horizon-relative roll.
    // At a vertical attitude, horizon-relative roll is undefined.
    LOCAL forward_vector IS SHIP:FACING:FOREVECTOR.
    LOCAL top_vector IS SHIP:FACING:TOPVECTOR.
    LOCAL right_vector IS SHIP:FACING:STARVECTOR.
    LOCAL local_up IS SHIP:UP:VECTOR.

    LOCAL projected_up IS local_up
        - forward_vector * VDOT(local_up, forward_vector).

    // Count engines currently producing thrust.
    LOCAL engines IS LIST().
    LIST ENGINES IN engines.

    LOCAL active_engine_count IS 0.
    FOR engine IN engines {
        IF engine:THRUST > 0 {
            SET active_engine_count TO active_engine_count + 1.
        }
    }

    LOCAL east IS VCRS(local_up, SHIP:NORTH:VECTOR).
    LOCAL trig_x IS VDOT(SHIP:NORTH:VECTOR, forward_vector).
    LOCAL trig_y IS VDOT(east, forward_vector).
    LOCAL hdg IS ARCTAN2(trig_y, trig_x).
    IF hdg < 0 { SET hdg TO (360+hdg). }

    SET MEASURED_PITCH TO ARCSIN(MAX(-1, MIN(1, VDOT(forward_vector, local_up)))).
    SET MEASURED_HEADING TO hdg.
    SET MEASURED_ROLL TO SHIP:FACING:ROLL.
    SET MEASURED_THRUST TO SHIP:MAXTHRUST * throttle.

    // Stock KSP: atmosphere rotates with the surface and has no wind.
    LOCAL air_speed IS SHIP:VELOCITY:SURFACE:MAG.
    LOCAL dynamic_pressure_pa IS SHIP:Q * 101325.

    // Infer density from q = 0.5 * rho * v^2.
    // At zero speed, q cannot tell us the density: use -1 as "unknown".
    LOCAL air_density IS -1.
    IF air_speed > 0.001 {
        SET air_density TO 2 * dynamic_pressure_pa / (air_speed ^ 2).
    }

    // Ferram Mod
    LOCAL _cd TO 0.
    IF ADDONS:FAR:AVAILABLE {
        SET _cd TO ADDONS:FAR:DRAGCOEF.
    }.

    LOCAL approximate_thrust_vector IS forward_vector * MEASURED_THRUST.

    LOCAL sample IS LEXICON(
        "MET", MISSIONTIME,
        "ALTITUDE", SHIP:ALTITUDE,
        "LATITUDE", SHIP:GEOPOSITION:LAT,
        "LONGITUDE", SHIP:GEOPOSITION:LNG,
        "VELOCITY", velocity_vector:MAG,
        "VERTICAL_VELOCITY", SHIP:VERTICALSPEED,
        "AIR_RELATIVE_VELOCITY", air_speed,
        "TOTAL_THRUST", MEASURED_THRUST,
        "AIR_DENSITY", air_density,
        "DRAG_COEF", _cd,
        "TARGET_PITCH", TARGET_PITCH,
        "MEASURED_PITCH", MEASURED_PITCH,
        "STAGE_FUEL_REMAINING", getStageFuelMass(),
        "VESSEL_MASS", SHIP:MASS * 1000,
        "GRAVITY_MAGNITUDE", SHIP:BODY:MU
    ).
    
    WriteTelemetrySample(sample).
    RETURN TRUE.
}

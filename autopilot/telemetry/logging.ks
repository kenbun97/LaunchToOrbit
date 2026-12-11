GLOBAL TELEMETRY_FILE IS 0.
GLOBAL TELEMETRY_FILENAME IS "".
GLOBAL TELEMETRY_STATUS IS "INACTIVE".

FUNCTION PadTwoDigits {
    PARAMETER number.

    LOCAL whole IS FLOOR(number).

    IF whole < 10 {
        RETURN "0" + whole.
    }

    RETURN "" + whole.
}

FUNCTION CreateTelemetryFile {
    // Capture the time once so all fields use the same timestamp.
    LOCAL stamp IS TIME.

    SET TELEMETRY_FILENAME TO "/logs/"
        + MISSION_CONFIG["VESSEL_NAME"]
        + "_Y" + stamp:YEAR
        + "_D" + stamp:DAY
        + "_" + PadTwoDigits(stamp:HOUR)
        + "-" + PadTwoDigits(stamp:MINUTE)
        + "-" + PadTwoDigits(stamp:SECOND)
        + "_1.csv".

    LOCAL header IS "MET,ALTITUDE,LATITUDE,LONGITUDE,VELOCITY,VERTICAL_VELOCITY,AIR_RELATIVE_VELOCITY,THROTTLE,TOTAL_THRUST,PRESSURE,DYNAMIC_PRESSURE,TEMPERATURE,DENSITY,DRAG_COEF,TARGET_PITCH,MEASURED_PITCH,STAGE_FUEL_REMAINING,VESSEL_MASS,GRAVITY_MAGNITUDE".
    LOG header TO TELEMETRY_FILENAME.

    SET TELEMETRY_FILE TO OPEN(TELEMETRY_FILENAME).
    SET TELEMETRY_STATUS TO "RECORDING".

    PRINT "Telemetry file created: " + TELEMETRY_FILENAME.
}


FUNCTION WriteTelemetrySample {
    PARAMETER sample.

    IF TELEMETRY_FILE = 0 {
        RETURN.
    }

    LOCAL line IS sample["MET"] + "," + sample["ALTITUDE"] + "," + sample["LATITUDE"] + "," + sample["LONGITUDE"] + "," + sample["VELOCITY"].
    SET line TO line + "," + sample["VERTICAL_VELOCITY"] + "," + sample["AIR_RELATIVE_VELOCITY"] + "," + sample["THROTTLE"].
    SET line TO line + "," + sample["TOTAL_THRUST"] + "," + sample["PRESSURE"] + "," + sample["DYNAMIC_PRESS"] + "," + sample["AREA"] + "," + sample["TEMPERATURE"] + "," + sample["DENSITY"] + "," + sample["DRAG_COEF"].
    SET line TO line + "," + sample["TARGET_PITCH"] + "," + sample["MEASURED_PITCH"].
    SET line TO line + "," + sample["STAGE_FUEL_REMAINING"] + "," + sample["VESSEL_MASS"].
    SET line TO line + "," + sample["GRAVITY_MAGNITUDE"].

    TELEMETRY_FILE:WRITELN(line).
}

FUNCTION CloseTelemetryFile {
    SET TELEMETRY_STATUS TO "INACTIVE".
    IF TELEMETRY_FILE <> 0 {
        SET TELEMETRY_FILE TO 0.
        PRINT "Telemetry file closed.".
    }
}

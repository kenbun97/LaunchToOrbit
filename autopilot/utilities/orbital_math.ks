FUNCTION AltitudeToRadius {
    PARAMETER _altitude.
    RETURN SHIP:BODY:RADIUS + _altitude.
}

FUNCTION CalculateSemimajorAxis {
    PARAMETER _periapsis, _apoapsis.
    RETURN (_periapsis + _apoapsis) / 2 + SHIP:BODY:RADIUS.
}

FUNCTION CalculateEccentricity {
    PARAMETER _periapsis, _apoapsis.
    RETURN (_apoapsis - _periapsis) / (_apoapsis + _periapsis).
}

FUNCTION CalculateMeanMotion {
    PARAMETER semimajor_axis.
    LOCAL mu IS SHIP:BODY:MU.
    RETURN SQRT(mu / (semimajor_axis ^ 3)).
}

FUNCTION CalculateOrbitalPeriod {
    PARAMETER semimajor_axis.
    LOCAL n IS CalculateMeanMotion(semimajor_axis).
    RETURN 2 * 3.14159 / n.
}

FUNCTION GetBodyParameter {
    PARAMETER body_name, parameter_name.
    
    IF parameter_name = "RADIUS" {
        RETURN SHIP:BODY:RADIUS.
    } ELSE IF parameter_name = "MU" {
        RETURN SHIP:BODY:MU.
    } ELSE IF parameter_name = "ATMOSPHERE_HEIGHT" {
        RETURN SHIP:BODY:ATM:HEIGHT.
    }
    
    RETURN 0.
}

FUNCTION PredictApoapsis {
    RETURN SHIP:APOAPSIS.
}

FUNCTION PredictPeriapsis {
    RETURN SHIP:PERIAPSIS.
}

FUNCTION EstimateCircularizationBurnTime {
    PARAMETER target_periapsis_altitude.

    LOCAL mu IS SHIP:BODY:MU.
    LOCAL body_radius IS SHIP:BODY:RADIUS.

    // Current orbital geometry
    LOCAL apoapsis_radius IS body_radius + SHIP:ORBIT:APOAPSIS.
    LOCAL current_periapsis_radius IS body_radius + SHIP:ORBIT:PERIAPSIS.

    // Desired orbital geometry
    LOCAL target_periapsis_radius IS body_radius + target_periapsis_altitude.

    // Semi-major axes
    LOCAL current_sma IS (apoapsis_radius + current_periapsis_radius) / 2.
    LOCAL target_sma IS (apoapsis_radius + target_periapsis_radius) / 2.

    // Current and desired velocity at apoapsis
    LOCAL current_velocity IS SQRT(mu * (2 / apoapsis_radius - 1 / current_sma)).
    LOCAL target_velocity IS SQRT(mu * (2 / apoapsis_radius - 1 / target_sma)).

    // Required velocity change
    LOCAL delta_v IS ABS(target_velocity - current_velocity).

    // Current acceleration (kN / tonnes = m/s^2)
    LOCAL thrust IS SHIP:AVAILABLETHRUST.
    LOCAL _mass IS SHIP:MASS.

    IF thrust <= 0 OR _mass <= 0 {
        RETURN -1.
    }

    LOCAL acceleration IS thrust / _mass.

    RETURN delta_v / acceleration.
}

FUNCTION stage_burn_time {
    LOCAL flow TO 0.
    LIST ENGINES IN eng_list.
    FOR eng IN eng_list {
        IF eng:IGNITION AND NOT eng:FLAMEOUT {
            // Mass flow rate in metric tons/sec: Thrust (kN) / (Isp * g0)
            SET flow TO flow + (eng:AVAILABLETHRUST / (eng:ISP * 9.80665)).
        }
    }
    IF flow <= 0 RETURN 0.
    RETURN (SHIP:MASS - SHIP:DRYMASS) / flow.
}

FUNCTION getStageFuelMass {
  LOCAL fuelMass IS 0.
  LOCAL fuelTypes IS LIST("LIQUIDFUEL", "OXIDIZER", "SOLIDFUEL").

  FOR res IN STAGE:RESOURCES {
    IF fuelTypes:CONTAINS(res:NAME) {
      SET fuelMass TO fuelMass + (res:AMOUNT * res:DENSITY).
    }
  }
  
  RETURN fuelMass * 1000. // Returns mass in metric tonnes (kg)
}
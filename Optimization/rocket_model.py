import os
import numpy as np
from math import sin, cos, degrees, radians


# Columns match the in-game telemetry written by autopilot/telemetry/logging.ks
# so a simulated run and a flown run can be plotted with the same column names.
# Thrust, fuel and mass use kOS units (kN and tonnes) for the same reason.
TELEMETRY_HEADER = (
    "MET,ALTITUDE,LATITUDE,VELOCITY,VERTICAL_VELOCITY,AIR_RELATIVE_VELOCITY,THROTTLE,TOTAL_THRUST,"
    "PRESSURE,DYNAMIC_PRESSURE,DENSITY,DRAG_COEF,AREA,TARGET_PITCH,MEASURED_PITCH,"
    "STAGE_FUEL_REMAINING,VESSEL_MASS,GRAVITY_MAGNITUDE"
)

def open_telemetry_file(path):
    """
    Open a simulated-telemetry CSV for writing and emit the header row.

    The log directory is created if it does not exist; without the header the
    file cannot be read back by csv.DictReader.
    """
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)

    handle = open(path, mode='w', newline='', encoding='utf-8')
    handle.write(TELEMETRY_HEADER + "\n")
    return handle


class Engine:
    """
    Simplified KSP engine model.

    Assumes approximately constant propellant mass flow
    at a given throttle setting.
    """

    G0 = 9.80665

    def __init__(
        self,
        thrust_vac,
        isp_vac,
        isp_sl,
        pressure_sl=101325
    ):
        self.thrust_vac = thrust_vac
        self.isp_vac = isp_vac
        self.isp_sl = isp_sl
        self.pressure_sl = pressure_sl

        # Full-throttle propellant mass flow at vacuum
        self.mass_flow_full = (thrust_vac / (isp_vac * self.G0))

    def get_isp(self, pressure):
        """
        Approximate Isp as a function of ambient pressure.
        """

        ratio = np.clip(
            pressure / self.pressure_sl,
            0,
            1
        )

        return (
            self.isp_vac
            + ratio * (self.isp_sl - self.isp_vac)
        )

    def get_performance(self, throttle, pressure):
        """
        Returns:
            thrust (N)
            mass_flow (kg/s)
            effective_exhaust_velocity (m/s)
        """

        isp = self.get_isp(pressure)

        mass_flow = self.mass_flow_full * throttle

        thrust = mass_flow * isp * self.G0

        exhaust_velocity = isp * self.G0

        return thrust, mass_flow, exhaust_velocity


class Rocket:
    """
    Simulates a 2D rocket launch using polar coordinates.

    Position:
        pos[0] = r       (distance from planet center, m)
        pos[1] = theta   (angular position, rad)

    Velocity:
        vel[0] = vr      (radial velocity, m/s)
        vel[1] = vt      (tangential velocity, m/s)

    Attitude:
        0 degrees  = local horizontal
        90 degrees = radially outward

    Engine dictionary (one per stage):
        momentum_thrust : mdot * exhaust_velocity (N)
        exhaust_press   : exhaust pressure (Pa)
        exhaust_area    : nozzle exit area (m^2)
        mass_flow       : propellant mass flow (kg/s)

    Stage masses:
        mi[i] = mass at beginning of stage i
        mf[i] = mass at burnout of stage i, before separation

    All quantities use SI units.
    """

    def __init__(self,mi,mf,A,planet,mu,pos=None,vel=None,att=90,max_att_rate=10,waypoint_list=None,engine_objs=None,q_limit=0.0,throttle_floor=0.0):
        # Stage information
        self.mi = np.asarray(mi, dtype=float)
        self.mf = np.asarray(mf, dtype=float)
        self.engine_objs = engine_objs if engine_objs is not None else []
        self.A = np.asarray(A, dtype=float)
        self.stage = 0
        self.last_stage = len(self.mi)-1
        self.mass = self.mi[0]
        self.burnout = False
        self.fuel_burned = 0

        # Planet information
        self.mu = mu
        self.planet = planet
        self.planet_radius = planet.radius
        self.planet_rotation = planet.rotation
        
        # Waypoint list for interpolation
        self.waypoint_list = waypoint_list if waypoint_list is not None else []

        # Dynamic-pressure throttle limiter. q_limit <= 0 disables it, which
        # reproduces the previous behaviour exactly.
        self.q_limit = float(q_limit)
        self.throttle_floor = float(throttle_floor)
        self.last_simulation_max_q = 0.0
        
        self.last_simulation_fuel_in_atm = 0.0
        self.last_simulation_fuel_post = 0.0
        self.last_simulation_apoapsis = 0.0
        self.last_simulation_periapsis = 0.0

        # Position and velocity
        self.pos = np.array(pos if pos is not None else [0, 0], dtype=float)
        self.vel = np.array(vel if vel is not None else [0, 0], dtype=float)

        # Attitude
        self.att = att
        self.att_dot = 0
        self.max_att_rate = max_att_rate

        # Path
        self._init_paths()

        # Basic validation
        n = len(self.mi)

        if len(self.mf) != n or len(self.engine_objs) != n:
            raise ValueError("Stage arrays must have equal lengths.")

        if len(self.A) != n:
            raise ValueError("One cross-sectional area is required per stage.")

        if np.any(self.mi <= 0) or np.any(self.mf <= 0):
            raise ValueError("Stage masses must be positive.")

        if np.any(self.mi <= self.mf):
            raise ValueError("Each stage must have positive propellant mass.")

        if any(e.mass_flow_full <= 0 for e in self.engine_objs):
            raise ValueError("Mass flow must be positive.")

        for stage in range(self.last_stage):
            if self.mi[stage+1] > self.mf[stage]:
                raise ValueError(f"Stage {stage+1} has a greater inital mass than stage {stage} final mass")
            
        total_fuel = 0
        for stage in range(len(self.mi)):
            total_fuel += mi[stage] - mf[stage]
        print(f"Rocket initialzed with {len(self.mi)} stages and {total_fuel}kg of fuel")

    def _init_paths(self):
        self.t_list = []
        self.r_list = []
        self.theta_list = []
        self.v0_list = []
        self.v1_list = []
        self.thrust_list = []
        self.pitch_list = []
        return

    def check_stage(self):
        """
        Check whether the current stage has burned out.
        Stage mass is reset to the next stage's initial mass,
        accounting for discarded hardware.
        """
        # If stage is out of fuel, stage the rocket
        if self.stage >= self.last_stage:
            return
        if self.mass <= self.mf[self.stage]:
            self.stage += 1
            # IF the next stage exists
            if self.stage < len(self.mi):
                self.mass = self.mi[self.stage]
        return

    def interpolate_waypoint(self, altitude):
        """
        Interpolate pitch and throttle from waypoint list at current altitude.
        
        Returns: (pitch_degrees, throttle)
        If no waypoints, returns (90, 1.0) as default.
        """
        if not self.waypoint_list or len(self.waypoint_list) == 0:
            return 90.0, 1.0
        
        waypoints = sorted(self.waypoint_list, key=lambda w: w[0])
        
        if altitude <= waypoints[0][0]:
            return waypoints[0][1], waypoints[0][2]
        
        if altitude >= waypoints[-1][0]:
            return waypoints[-1][1], waypoints[-1][2]
        
        for i in range(len(waypoints) - 1):
            alt1, pitch1, throttle1 = waypoints[i]
            alt2, pitch2, throttle2 = waypoints[i + 1]
            
            if alt1 <= altitude <= alt2:
                frac = (altitude - alt1) / (alt2 - alt1)
                pitch = pitch1 + frac * (pitch2 - pitch1)
                throttle = throttle1 + frac * (throttle2 - throttle1)
                return pitch, throttle
        
        return 90.0, 1.0

    def dynamic_pressure(self):
        """
        Dynamic pressure (Pa) against the rotating atmosphere at the
        current state.
        """
        altitude = self.pos[0] - self.planet_radius
        dens = self.planet.density(altitude)
        v_atm = self.planet.atmospheric_velocity(self.pos[0])
        v_rel = np.array([self.vel[0], self.vel[1] - v_atm])
        return 0.5 * dens * float(v_rel @ v_rel)

    def apply_q_limit(self, throt):
        """
        Throttle back to hold dynamic pressure near q_limit.

        The commanded throttle is scaled by q_limit / q whenever q exceeds the
        limit, which is the usual first-order correction: thrust is reduced in
        proportion to the overshoot rather than cut outright.

        throttle_floor bounds how far the limiter may throttle down, so the
        vehicle cannot be left with too little thrust to keep climbing. The
        limiter only ever reduces throttle: a commanded zero stays zero, and
        the floor never raises throttle above what was commanded.
        """
        if self.q_limit <= 0 or throt <= 0:
            return throt

        q = self.dynamic_pressure()

        if q <= self.q_limit:
            return throt

        limited = throt * (self.q_limit / q)

        return max(limited, min(self.throttle_floor, throt))

    def update_attitude(self, attitude_inp, dt):
        """
        Simple kinematic attitude controller.

        Limits the angular velocity but does not yet model
        rotational inertia or control torque.
        """
        old_att = self.att
        max_change = self.max_att_rate * dt
        change = np.clip(attitude_inp - self.att, -max_change, max_change)
        self.att += change
        self.att_dot = change / dt
        return

    def rocket_update(self, throt, attitude_inp, dt, Cd=0.20, time_elapsed=0.0, telemetry_file=None):
        """
        Advance rocket simulation by dt seconds.

        Inputs:
            throt         : throttle, 0 to 1
            attitude_inp  : desired attitude, degrees
            dt            : timestep, seconds
            Cd            : drag coefficient
            time_elapsed  : mission elapsed time at the start of the step, s
            telemetry_file: optional open file for a simulated telemetry row
        """

        if dt <= 0:
            raise ValueError("Timestep must be positive.")

        throt = np.clip(throt, 0, 1)

        # Check staging
        self.check_stage()

        # Get atmospheric properties
        altitude = self.pos[0] - self.planet_radius
        dens = self.planet.density(altitude)
        press = self.planet.pressure(altitude)
        v_atm = self.planet.atmospheric_velocity(self.pos[0])

        # Hold dynamic pressure down. This is evaluated on the pre-step state,
        # the same state the commanded throttle applies to.
        q = self.dynamic_pressure()
        self.last_simulation_max_q = max(self.last_simulation_max_q, q)
        throt = self.apply_q_limit(throt)

        # Update attitude
        self.update_attitude(attitude_inp, dt)
        alpha = radians(self.att)

        # Current engine
        engine_obj = self.engine_objs[self.stage] if self.engine_objs else None

        # Calculate thrust
        if engine_obj is None:
            T, mdot, ve = 0.0, 0.0, 0.0
        else:
            T, mdot, ve = engine_obj.get_performance(throttle=throt, pressure=press)

        # An engine cannot burn propellant the stage does not have.
        # Limit the mass flow to what remains and recompute thrust from it,
        # otherwise the final stage thrusts forever on zero propellant.
        propellant_remaining = max(self.mass - self.mf[self.stage], 0.0)

        if mdot * dt > propellant_remaining:
            mdot = propellant_remaining / dt
            T = mdot * ve
            if self.stage >= self.last_stage:
                self.burnout = True

        # Thrust components: [radial, tangential]
        T_vec = T * np.array([sin(alpha), cos(alpha)])

        # Relative velocity to atmosphere
        v_rel = np.array([self.vel[0], self.vel[1] - v_atm])
        v_rel_mag = np.linalg.norm(v_rel)
        v_rel_hat = v_rel / v_rel_mag if v_rel_mag > 0 else np.array([0, 0])

        # Drag force
        dyn_p = 0.5 * dens * v_rel_mag**2
        D = (-dyn_p * Cd * self.A[self.stage] * v_rel_hat)
        # Gravity (radially inward)
        G = np.array([-self.mu * self.mass / self.pos[0]**2, 0])

        # Total forces
        F = T_vec + D + G

        # Polar-coordinate equations of motion
        r = self.pos[0]
        vr, vt = self.vel
        ar = F[0] / self.mass + vt**2 / r
        at = F[1] / self.mass - vr * vt / r
        acceleration = np.array([ar, at])

        # Update velocity
        self.vel += acceleration * dt

        # Update position. The angular rate is v_theta / r evaluated at the
        # radius used for the step, not at the already-advanced radius.
        self.pos[0] += self.vel[0] * dt
        self.pos[1] += (self.vel[1] / r) * dt

        # The rocket cannot pass through the surface. While it is still held
        # down, it co-rotates with the planet instead of free-falling.
        if self.pos[0] < self.planet_radius:
            self.pos[0] = self.planet_radius
            if self.vel[0] < 0:
                self.vel[0] = 0.0
                self.vel[1] = self.planet.atmospheric_velocity(self.planet_radius)

        self.mass -= mdot * dt
        self.fuel_burned += mdot * dt

        # Prevent mass from dropping below stage burnout mass
        self.mass = max(self.mass, self.mf[self.stage])

        # Update graphs
        self.r_list.append(self.pos[0] - self.planet_radius)
        self.theta_list.append(self.pos[1])
        self.v0_list.append(self.vel[0])
        self.v1_list.append(self.vel[1])
        self.thrust_list.append(T)
        self.pitch_list.append(self.att)

        if telemetry_file:
            # The row describes the state after the step, so it is stamped at
            # the end of the step and the propellant is re-read post-burn.
            self.write_telemetry_row(
                telemetry_file,
                time_elapsed + dt,
                target_pitch=attitude_inp,
                air_vel=v_rel_mag,
                throttle=throt,
                thrust=T,
                press=press / 1000.0,
                dynamic_pressure=dyn_p / 1000.0,
                density=dens / 1000.0,
                Cd=Cd,
                area=self.A[self.stage]
            )
        return

    def write_telemetry_row(self, telemetry_file, met, target_pitch, air_vel, throttle, thrust,
                            press, dynamic_pressure, density, Cd, area):
        """
        Append one simulated telemetry sample in the same CSV layout the
        in-game logger writes (see autopilot/telemetry/logging.ks).

        kOS units are used so simulated and flown logs overlay directly:
        thrust in kN, masses in tonnes. The 2D model has no latitude, so the
        downrange angle is reported in that column.
        """
        altitude = self.pos[0] - self.planet_radius
        propellant_remaining = max(self.mass - self.mf[self.stage], 0.0)

        fields = (
            met,
            altitude,
            degrees(self.pos[1]),
            np.linalg.norm(self.vel),
            self.vel[0],
            air_vel,
            throttle,
            thrust / 1000.0,
            press,
            dynamic_pressure,
            density,
            Cd,
            area,
            target_pitch,
            self.att,
            propellant_remaining,
            self.mass,
            self.mu / self.pos[0] ** 2
        )

        telemetry_file.write(",".join(f"{value:.6f}" for value in fields) + "\n")
        return

    def rocket_simulate(self, waypoint_list, burn_calculator, dt=1.0, max_time=3600.0):
        """
        Simulate complete rocket launch from launch pad to orbit.
        
        Resets rocket to launch conditions, simulates atmospheric phase,
        then applies post-atmospheric correction burns.
        
        Args:
            waypoint_list: List of (altitude, pitch, throttle) tuples for ascent
            burn_calculator: PostAtmosphericBurnCalculator instance
            dt: Timestep (seconds)
            max_time: Maximum simulation time (seconds)
        
        Returns:
            (fuel_used, orbit_achieved)
            fuel_used: Total propellant mass consumed (kg)
            orbit_achieved: Boolean indicating if target orbit was reached
        """
        atm_height = self.planet.atmosphere.height if self.planet.atmosphere else 70000.0
        
        self.pos = np.array([self.planet_radius, 0], dtype=float)
        # The launch pad co-rotates with the planet, so the rocket already has
        # the surface tangential velocity in the inertial frame it is
        # integrated in.
        self.vel = np.array(
            [0.0, self.planet.atmospheric_velocity(self.planet_radius)],
            dtype=float
        )
        self.att = 90
        self.att_dot = 0
        self.stage = 0
        self.mass = self.mi[0]
        self.burnout = False
        self.fuel_burned = 0
        self.waypoint_list = waypoint_list
        self.last_simulation_max_q = 0.0
        self._init_paths()
        success = False
        
        time_elapsed = 0.0
        while time_elapsed < max_time:
            altitude = self.pos[0] - self.planet_radius
            
            if altitude > atm_height:
                break
            
            pitch, throttle = self.interpolate_waypoint(altitude)
            self.rocket_update(throttle, pitch, dt)
            self.t_list.append(time_elapsed)
            time_elapsed += dt
        
        final_altitude = self.pos[0] - self.planet_radius
        final_velocity = np.linalg.norm(self.vel)
        r = self.pos[0]
        
        dv, fuel_post_burns, success, final_apoapsis, final_periapsis = burn_calculator.calculate_burns(self)
        
        total_fuel_used = self.fuel_burned + fuel_post_burns
        
        self.last_simulation_fuel_in_atm = self.fuel_burned
        self.last_simulation_fuel_post = fuel_post_burns
        self.last_simulation_apoapsis = final_apoapsis
        self.last_simulation_periapsis = final_periapsis
        
        return total_fuel_used, success

    def calculate_orbital_elements(self, r):
        """
        Calculate apoapsis, periapsis, and eccentricity from current state.
        
        Uses vis-viva equation and angular momentum.
        """
        v_total = np.linalg.norm(self.vel)
        vr = self.vel[0]
        vt = self.vel[1]
        
        specific_orbital_energy = (v_total**2 / 2) - (self.mu / r)
        
        if abs(specific_orbital_energy) < 1e-6:
            a = float('inf')
        else:
            a = -self.mu / (2 * specific_orbital_energy)
        
        h = r * vt
        
        if abs(h) < 1e-6:
            eccentricity = 1.0
            periapsis = 0.0
            apoapsis = 0.0
        else:
            p = h**2 / self.mu
            
            eccentricity = np.sqrt(1 + (2 * specific_orbital_energy * h**2) / (self.mu**2))
            
            if a > 0 and eccentricity < 1:
                periapsis = a * (1 - eccentricity) - self.planet_radius
                apoapsis = a * (1 + eccentricity) - self.planet_radius
            else:
                periapsis = 0.0
                apoapsis = 0.0
        
        return apoapsis, periapsis, eccentricity


def validate_pitch_rate_constraint(waypoint_list, max_rate_deg_per_500m=5.0):
    """
    Validate that pitch-rate constraints are satisfied across waypoints.
    
    Constraint: pitch angle can change by at most max_rate_deg_per_500m 
                for every 500 m of altitude gain.
    
    Returns: (is_valid, violation_info)
             is_valid: True if constraint satisfied
             violation_info: description of first violation found, or None
    """
    if not waypoint_list or len(waypoint_list) < 2:
        return True, None
    
    waypoints = sorted(waypoint_list, key=lambda w: w[0])
    
    for i in range(len(waypoints) - 1):
        alt1, pitch1, _ = waypoints[i]
        alt2, pitch2, _ = waypoints[i + 1]
        
        altitude_gain = alt2 - alt1
        pitch_change = abs(pitch2 - pitch1)
        
        if altitude_gain > 0:
            max_allowed_pitch_change = (altitude_gain / 500.0) * max_rate_deg_per_500m
            
            if pitch_change > max_allowed_pitch_change:
                info = (f"Pitch rate violation between waypoints {i} and {i+1}: "
                       f"change={pitch_change:.2f}°, max_allowed={max_allowed_pitch_change:.2f}°")
                return False, info
    
    return True, None

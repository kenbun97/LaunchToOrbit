import numpy as np
from math import sin, cos, radians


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
        self.mass_flow_full = (
            thrust_vac / (isp_vac * self.G0)
        )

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

    def __init__(self,mi,mf,eng,A,planet,mu,pos=None,vel=None,att=90,max_att_rate=10):
        # Stage information
        self.mi = np.asarray(mi, dtype=float)
        self.mf = np.asarray(mf, dtype=float)
        self.eng = eng
        self.A = np.asarray(A, dtype=float)
        self.stage = 0
        self.mass = self.mi[0]
        self.burnout = False

        # Planet information
        self.mu = mu
        self.planet_rotation = planet_rotation

        # Position and velocity
        self.pos = np.array(pos if pos is not None else [0, 0], dtype=float)
        self.vel = np.array(vel if vel is not None else [0, 0], dtype=float)

        # Attitude
        self.att = att
        self.att_dot = 0
        self.max_att_rate = max_att_rate

        # Basic validation
        n = len(self.mi)

        if len(self.mf) != n or len(self.eng) != n:
            raise ValueError("Stage arrays must have equal lengths.")

        if len(self.A) != n:
            raise ValueError("One cross-sectional area is required per stage.")

        if np.any(self.mi <= 0) or np.any(self.mf <= 0):
            raise ValueError("Stage masses must be positive.")

        if np.any(self.mi <= self.mf):
            raise ValueError("Each stage must have positive propellant mass.")

        if any(e["mass_flow"] <= 0 for e in self.eng):
            raise ValueError("Mass flow must be positive.")

        for stage in range(len(self.mi)-1):
            if self.mi[stage+1] < self.mf[stage]:
                raise ValueError(f"Stage {stage} has a lower final mass than stage {stage} final mass")

    def check_stage(self):
        """
        Check whether the current stage has burned out.
        Stage mass is reset to the next stage's initial mass,
        accounting for discarded hardware.
        """
        if self.mass <= self.mf[self.stage]:
            self.stage += 1
            self.mass = self.mi[self.stage]
        return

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

    def rocket_update(self, throt, attitude_inp, dt, Cd=0.5):
        """
        Advance rocket simulation by dt seconds.

        Inputs:
            throt       : throttle, 0 to 1
            attitude_inp: desired attitude, degrees
            dt          : timestep, seconds
            dens        : atmospheric density, kg/m^3
            press       : ambient pressure, Pa
            Cd          : drag coefficient
        """

        if dt <= 0:
            raise ValueError("Timestep must be positive.")

        throt = np.clip(throt, 0, 1)

        # Check staging
        self.check_stage()

        # Get atmospheric properties
        altitude = self.pos[0] - self.planet_radius
        dens = self.planet.atmosphere.density(altitude)
        press = self.planet.atmosphere.pressure(altitude)
        v_atm = self.planet.atmospheric_velocity(self.pos[0])

        # Update attitude
        self.update_attitude(attitude_inp, dt)
        alpha = radians(self.att)

        # Current engine
        engine = self.eng[self.stage]

        # Calculate thrust
        max_thrust = (engine["momentum_thrust"] + (engine["exhaust_press"] - press) * engine["exhaust_area"])
        T, mdot, ve = engine.get_performance(throttle=0.8,pressure=50000)

        # Thrust components: [radial, tangential]
        T_vec = T * np.array([sin(alpha), cos(alpha)])

        # Relative velocity to atmosphere
        v_rel = np.array([self.vel[0], self.vel[1] - v_atm])
        v_rel_mag = np.linalg.norm(v_rel)

        # Drag force
        D = (-0.5 * dens * Cd * self.A[self.stage] * v_rel_mag * v_rel)
        # Gravity (radially inward)
        G = np.array([-self.mu * self.mass / self.pos[0]**2, 0])

        # Total forces
        F = T_vec + D + G

        # Polar-coordinate equations of motion
        vr, vt = self.vel
        ar = F[0] / self.mass + vt**2 / self.pos[0]
        at = F[1] / self.mass - vr * vt / self.pos[0]
        acceleration = np.array([ar, at])

        # Update velocity
        self.vel += acceleration * dt

        # Update position
        self.pos[0] += self.vel[0] * dt
        self.pos[1] += (self.vel[1] / self.pos[0] * dt)

        self.mass -= mdot * dt

        # Prevent mass from dropping below stage burnout mass
        self.mass = max(self.mass, self.mf[self.stage])
        return

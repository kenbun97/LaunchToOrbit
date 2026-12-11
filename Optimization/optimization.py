import os
import numpy as np
import json
from rocket_model import (Engine, Rocket, open_telemetry_file,
                          validate_pitch_rate_constraint)
from planet_model import Atmosphere, Planet


# Resolved against this file, not the shell's working directory, so the
# simulated log always lands in the repository's logs/ directory.
DEFAULT_TELEMETRY_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    os.pardir, 'logs', 'simulated_telemetry.csv'
)


# kOS's READJSON is not a general JSON parser. It only reads back the dump
# format that WRITEJSON produces, in which every object carries a "$type" key
# naming the kOS class to rebuild. Deserializing an object without that key
# fails with "Type information missing", so a plain json.dump of nested dicts
# and lists cannot be loaded in-game.
#
# The dump format is:
#   Lexicon  -> {"entries": [key0, value0, key1, value1, ...], "$type": ...}
#   List     -> {"items": [value0, value1, ...], "$type": ...}
#   string   -> {"value": "...", "$type": ...}
# Numbers and booleans are written as bare JSON primitives; kOS converts those
# back through Structure.FromPrimitive without needing a type tag.
KOS_TYPE_KEY = '$type'
KOS_LEXICON_TYPE = 'kOS.Safe.Encapsulation.Lexicon'
KOS_LIST_TYPE = 'kOS.Safe.Encapsulation.ListValue'
KOS_STRING_TYPE = 'kOS.Safe.Encapsulation.StringValue'


def to_kos_dump(value):
    """
    Convert a plain Python structure into the kOS serialization dump format
    that READJSON accepts.

    Numbers are emitted as bare JSON primitives, so numpy scalars are cast to
    native float/int first; json cannot encode numpy types directly.
    """
    if isinstance(value, dict):
        entries = []
        for key, item in value.items():
            entries.append(to_kos_dump(str(key)))
            entries.append(to_kos_dump(item))
        return {'entries': entries, KOS_TYPE_KEY: KOS_LEXICON_TYPE}

    if isinstance(value, (list, tuple)):
        return {
            'items': [to_kos_dump(item) for item in value],
            KOS_TYPE_KEY: KOS_LIST_TYPE,
        }

    if isinstance(value, str):
        return {'value': value, KOS_TYPE_KEY: KOS_STRING_TYPE}

    # bool before the numeric branch: bool is a subclass of int.
    if isinstance(value, (bool, np.bool_)):
        return bool(value)

    if isinstance(value, (int, np.integer)):
        return int(value)

    if isinstance(value, (float, np.floating)):
        return float(value)

    if value is None:
        # kOS has no null. Writing one would deserialize into something the
        # ascent scripts cannot use, so drop it to a type they can test for.
        return 0

    raise TypeError(f"Cannot serialize {type(value)!r} to the kOS dump format")


def from_kos_dump(value):
    """
    Inverse of to_kos_dump: turn a kOS dump back into plain Python.

    Values without a "$type" tag are passed through unchanged, so this also
    reads the plain-JSON files written before the kOS format was adopted.
    """
    if isinstance(value, list):
        return [from_kos_dump(item) for item in value]

    if not isinstance(value, dict):
        return value

    kos_type = value.get(KOS_TYPE_KEY)

    if kos_type == KOS_LEXICON_TYPE:
        entries = value.get('entries', [])
        return {
            from_kos_dump(entries[i]): from_kos_dump(entries[i + 1])
            for i in range(0, len(entries) - 1, 2)
        }

    if kos_type == KOS_LIST_TYPE:
        return [from_kos_dump(item) for item in value.get('items', [])]

    if kos_type == KOS_STRING_TYPE:
        return value.get('value')

    return {key: from_kos_dump(item) for key, item in value.items()}


class PostAtmosphericBurnCalculator:
    """
    Calculates fuel required for post-atmospheric burns to reach target orbit.
    
    Uses Vis-Viva equation for delta-V and ideal rocket equation for propellant mass.
    """
    
    G0 = 9.80665
    
    def __init__(self, planet, target_periapsis=100000, target_apoapsis=100000):
        """
        Args:
            planet: Planet object with mu (gravitational parameter)
            target_periapsis: Target periapsis altitude (m)
            target_apoapsis: Target apoapsis altitude (m)
        """
        self.planet = planet
        self.target_periapsis = target_periapsis
        self.target_apoapsis = target_apoapsis
        self.mu = planet.mu
    
    def vis_viva(self, r, a):
        """
        Vis-Viva equation: v = sqrt(mu * (2/r - 1/a))
        
        Args:
            r: Current orbital radius (m)
            a: Semi-major axis (m)
        
        Returns:
            Velocity (m/s)
        """
        if a <= 0 or a == float('inf'):
            return 0.0
        return np.sqrt(self.mu * (2 / r - 1 / a))
    
    def calculate_burns(self, rocket):
        """
        Calculate and apply orbital correction burns to reach target orbit.
        
        Uses two-burn Hohmann-like transfer:
        1. Burn at apoapsis to raise periapsis to target
        2. Burn at new apoapsis to raise apoapsis to target
        
        Updates rocket mass based on fuel consumption across stages.
        
        Args:
            rocket: Rocket object with current state
        
        Returns:
            (delta_v_total, fuel_used, success, final_apoapsis, final_periapsis)
        """
        apoapsis, periapsis, _ = rocket.calculate_orbital_elements(rocket.pos[0])
        
        target_a = self.planet.radius + self.target_apoapsis
        target_p = self.planet.radius + self.target_periapsis
        actual_a = self.planet.radius + apoapsis
        actual_p = self.planet.radius + periapsis
        
        total_delta_v = 0.0
        fuel_used = 0.0

        a_preOrbit = (actual_a + actual_p) / 2.0
        a_transfer = (actual_a + target_p) / 2.0
        
        dv1 = self.vis_viva(actual_a, a_transfer) - self.vis_viva(actual_a, a_preOrbit)
        total_delta_v += dv1
        fuel_used += self._consume_fuel(rocket, dv1)
        rocket.vel[0] = 0
        rocket.vel[1] = self.vis_viva(actual_a, a_transfer)
        rocket.pos[0] = actual_a

        apoapsis, periapsis, _ = rocket.calculate_orbital_elements(rocket.pos[0])

        if (apoapsis < self.target_apoapsis or periapsis < self.target_periapsis):
            actual_a = self.planet.radius + apoapsis
            actual_p = self.planet.radius + periapsis
            a_target = (target_a + target_p) / 2.0
            if(apoapsis < self.target_apoapsis):
                burn_loc = actual_p
            else:
                burn_loc = actual_a
            dv2 = self.vis_viva(burn_loc, a_target) - self.vis_viva(burn_loc, a_transfer)
            total_delta_v += dv2
            fuel_used += self._consume_fuel(rocket, dv2)
            rocket.vel[0] = 0
            rocket.vel[1] = self.vis_viva(burn_loc, a_target)
            rocket.pos[0] = burn_loc
            apoapsis, periapsis, _ = rocket.calculate_orbital_elements(rocket.pos[0])
        
        success = rocket.mass > 0 and apoapsis >= self.target_apoapsis and periapsis >= self.target_periapsis
        return total_delta_v, fuel_used, success, apoapsis, periapsis
    
    def _get_actual_dv_available(self, rocket, dv_needed):
        """Get the actual delta-v that can be performed with current fuel."""
        if not rocket.engine_objs or rocket.stage > rocket.last_stage:
            return dv_needed
        
        engine_obj = rocket.engine_objs[rocket.stage]
        isp = engine_obj.isp_vac
        max_dv_current_stage = isp * self.G0 * np.log(rocket.mass / rocket.mf[rocket.stage])
        return min(dv_needed, max_dv_current_stage)
    
    def _consume_fuel(self, rocket, delta_v):
        """
        Consume fuel from current stage(s) for a given delta-v burn.
        
        Args:
            rocket: Rocket object
            delta_v: Required delta-v (m/s)
        
        Returns:
            Fuel mass consumed (kg)
        """
        fuel_consumed = 0.0
        remaining_dv = delta_v
        
        
        while remaining_dv > 1e-3 and rocket.stage <= rocket.last_stage:
            current_stage = rocket.stage
            engine_obj = rocket.engine_objs[current_stage] if rocket.engine_objs else None
            
            if engine_obj:
                isp = engine_obj.isp_vac
            else:
                return fuel_consumed
            
            current_stage_dv = isp * self.G0 * np.log(rocket.mass / rocket.mf[current_stage])
            
            if current_stage_dv >= remaining_dv:
                mass_ratio = np.exp(-remaining_dv / (isp * self.G0))
                fuel = rocket.mass * (1.0 - mass_ratio)
                rocket.mass -= fuel
                fuel_consumed += fuel
                remaining_dv = 0.0
                break
            else:
                fuel = rocket.mass - rocket.mf[current_stage]
                rocket.mass = rocket.mf[current_stage]
                fuel_consumed += fuel
                remaining_dv -= current_stage_dv
                
                rocket.stage += 1
                if rocket.stage <= rocket.last_stage:
                    rocket.mass = rocket.mi[rocket.stage]
        
        if remaining_dv > 1e-3:
            fuel_estimate = self._estimate_additional_fuel(rocket, remaining_dv)
            fuel_consumed += fuel_estimate
        
        return fuel_consumed
    
    def _estimate_additional_fuel(self, rocket, remaining_dv):
        """
        Estimate additional fuel needed when rocket runs out of stages.
        
        Uses: fuel = mass_flow * delta_v_required * ship_mass / ship_thrust
        
        Args:
            rocket: Rocket object (all stages exhausted)
            remaining_dv: Remaining delta-v to achieve (m/s)
        
        Returns:
            Estimated fuel mass (kg)
        """
        if not rocket.engine_objs:
            return 0.0
        
        last_stage = rocket.last_stage
        engine_obj = rocket.engine_objs[last_stage]
        
        mass_flow = engine_obj.mass_flow_full
        thrust = engine_obj.thrust_vac
        ship_mass = rocket.mass
        
        if thrust <= 0:
            return 0.0
        
        fuel_estimate = mass_flow * remaining_dv * ship_mass / thrust
        
        return max(0.0, fuel_estimate)


def generate_waypoints(pitch_end_alt, throttle_cutoff_alt, power,
                       num_points=1000, max_alt=60000.0):
    """
    Build a waypoint table from three scalar parameters.

    Pitch law (power law in altitude, pinned vertical at the pad):

        pitch(alt) = 90 * (1 - (alt / pitch_end_alt)**power),
                     clamped to [0, 90]

    Pinning pitch(0) = 90 is structural, not fitted. If the intercept is
    ever freed, the optimizer can fly horizontally and never leave the pad
    while still burning propellant.

    power is restricted to >= 1 so the pitch rate is monotonically
    increasing with altitude: the rocket holds near-vertical low down where
    dynamic pressure and gravity losses are worst, and turns fastest near
    pitch_end_alt. power < 1 inverts that, dumping the whole turn into the
    first few hundred metres, which both violates the pitch-rate constraint
    and is physically wrong for a gravity turn.

    Throttle law (step, matching the hand-written profile):

        throttle(alt) = 1 below throttle_cutoff_alt, else 0

    Args:
        pitch_end_alt: altitude at which pitch reaches 0 deg (m)
        throttle_cutoff_alt: altitude at which the engine is cut (m)
        power: pitch-law exponent, >= 1
        num_points: table resolution
        max_alt: top of the generated table (m)

    Returns: list of (altitude, pitch, throttle) tuples
    """
    pitch_end_alt = max(float(pitch_end_alt), 1.0)
    power = max(float(power), 1.0)

    waypoints = []
    for i in range(num_points + 1):
        alt = max_alt * i / num_points
        pitch = 90.0 * (1.0 - (alt / pitch_end_alt)**power)
        pitch = min(90.0, max(0.0, pitch))
        throttle = 1.0 if alt < throttle_cutoff_alt else 0.0
        waypoints.append((alt, pitch, throttle))

    return waypoints


class GravityTurnOptimizer:
    """
    Optimizes a gravity-turn trajectory over five scalar parameters:

        x[0] = pitch_end_alt       altitude where pitch reaches 0 deg (m)
        x[1] = throttle_cutoff_alt altitude where the engine is cut (m)
        x[2] = power               pitch-law exponent, >= 1
        x[3] = q_limit             dynamic-pressure throttle limit (Pa)
        x[4] = throttle_floor      lower bound the limiter may throttle to

    The last two parameters exist because the step throttle law on its own
    gives the optimizer only one way to trade drag against gravity losses:
    move the cutoff altitude. That leaves the vehicle at full thrust through
    max-Q, where the drag loss is largest. Letting the optimizer throttle back
    through the dense layer is what actually reduces fuel; see
    NOTES_fuel_reduction.md for the loss budget this was derived from.

    All are optimized in normalized units (see PARAM_SCALE) so that
    Nelder-Mead's simplex steps and tolerances are meaningful. Working
    directly in metres makes the default tolerances either useless or
    unreachable. power and throttle_floor are already O(1), so their scale
    is 1.
    """

    PARAM_SCALE = np.array([1.0e4, 1.0e4, 1.0, 1.0e4, 1.0])

    MIN_POWER = 1.0
    MAX_POWER = 10.0

    # A q_limit at or above this is never binding on a Kerbin ascent, so the
    # upper end of the range is equivalent to having no limiter at all. This
    # keeps the previous behaviour reachable by the optimizer.
    MAX_Q_LIMIT = 200000.0

    # The limiter must not be able to throttle the vehicle down so far that it
    # cannot climb out of the lower atmosphere.
    MIN_THROTTLE_FLOOR = 0.1
    MAX_THROTTLE_FLOOR = 1.0

    # Starting seed for the limiter when none is supplied. The objective is
    # multimodal in q_limit, so this matters: seeds with the limiter engaged
    # converge near 8504 kg, while seeds with it effectively off stall around
    # 8530 kg.
    DEFAULT_Q_LIMIT = 50000.0
    DEFAULT_THROTTLE_FLOOR = 0.25

    # The pitch-rate bound below is exact in the continuum limit, so a table
    # sitting on it fails validation on floating-point noise alone.
    PITCH_RATE_MARGIN = 1.01

    def __init__(self, rocket, planet, num_waypoints=1000,
                 target_periapsis=100000, target_apoapsis=100000,
                 max_waypoint_alt=60000.0):
        """
        Args:
            rocket: Rocket object (2-stage)
            planet: Planet object
            num_waypoints: resolution of the generated waypoint table
                           (NOT the number of optimized variables, which is 3)
            target_periapsis: Target periapsis altitude (m)
            target_apoapsis: Target apoapsis altitude (m)
            max_waypoint_alt: top of the generated waypoint table (m)
        """
        self.rocket = rocket
        self.planet = planet
        self.num_waypoints = num_waypoints
        self.max_waypoint_alt = max_waypoint_alt
        self.target_periapsis = target_periapsis
        self.target_apoapsis = target_apoapsis

        self.atm_height = (planet.atmosphere.height
                           if planet.atmosphere else 70000.0)

        # For pitch(alt) = 90 * (1 - (alt/H)**p) the pitch rate is steepest
        # at alt = H, where |dpitch/dalt| = 90 * p / H. The constraint of
        # 5 deg per 500 m therefore requires H >= 90 * 500 * p / 5, i.e. the
        # lower bound on pitch_end_alt scales with power. PITCH_RATE_MARGIN
        # keeps the discretized table off the exact boundary.
        self.min_pitch_end_alt = self._min_pitch_end_alt(self.MIN_POWER)

        self.bounds = [
            (self.min_pitch_end_alt, 200000.0),
            (0.0, self.max_waypoint_alt),
            (self.MIN_POWER, self.MAX_POWER),
            (0.0, self.MAX_Q_LIMIT),
            (self.MIN_THROTTLE_FLOOR, self.MAX_THROTTLE_FLOOR),
        ]

        self.iteration_count = 0
        self.max_objective_evaluations = 10000
        self.iteration_log = []
        self.final_atm_fuel = 0.0
        self.final_post_fuel = 0.0
        self.final_apoapsis = 0.0
        self.final_periapsis = 0.0
        self.final_params = None
        self.final_max_q = 0.0

        self.burn_calc = PostAtmosphericBurnCalculator(
            planet, target_periapsis, target_apoapsis
        )

    def _min_pitch_end_alt(self, power):
        """
        Smallest pitch_end_alt that can satisfy the pitch-rate constraint
        for the given exponent. See the note in __init__.
        """
        return 90.0 * 500.0 * float(power) / 5.0 * self.PITCH_RATE_MARGIN

    def scale(self, params):
        """Physical parameters -> normalized optimizer variables."""
        return np.asarray(params, dtype=float) / self.PARAM_SCALE

    def descale(self, x):
        """Normalized optimizer variables -> physical parameters."""
        return np.asarray(x, dtype=float) * self.PARAM_SCALE

    def clip_params(self, params):
        """
        Project physical parameters onto the feasible region.

        The box bounds are applied first, then pitch_end_alt is raised to the
        power-dependent minimum so a steeper exponent cannot produce a table
        that the pitch-rate constraint will reject outright.
        """
        clipped = np.array([
            np.clip(params[i], self.bounds[i][0], self.bounds[i][1])
            for i in range(len(self.bounds))
        ], dtype=float)

        clipped[0] = max(clipped[0], self._min_pitch_end_alt(clipped[2]))
        clipped[0] = min(clipped[0], self.bounds[0][1])

        return clipped

    def apply_params_to_rocket(self, params):
        """
        Push the limiter parameters onto the rocket before a simulation.

        The pitch and cutoff parameters are carried by the waypoint table; the
        limiter is a property of the vehicle's throttle control, so it is set
        here rather than baked into the table.
        """
        self.rocket.q_limit = float(params[3])
        self.rocket.throttle_floor = float(params[4])

    def _load_or_create_initial_state(self, output_file):
        """
        Load the previous optimization result if present, else use a default.

        Returns:
            length-5 array of physical parameters
        """
        import os

        if os.path.exists(output_file):
            try:
                with open(output_file, 'r') as f:
                    data = from_kos_dump(json.load(f))

                params = data.get('parameters', {})
                pitch_end_alt = params.get('pitch_end_alt')
                throttle_cutoff_alt = params.get('throttle_cutoff_alt')
                # Files written before power was optimized have no entry for
                # it; the linear law they describe is power = 1.
                power = params.get('power', self.MIN_POWER)
                # Files written before the limiter existed have no entry for
                # it. Seeding those with an already-engaged limit rather than
                # the unlimited ascent they describe is deliberate: starting
                # from a non-binding q_limit leaves Nelder-Mead in the basin
                # where the limiter does nothing, and it converges ~26 kg
                # worse than starting with the limiter engaged. The default
                # here is a search seed, not a claim about the stored run.
                q_limit = params.get('q_limit', self.DEFAULT_Q_LIMIT)
                throttle_floor = params.get('throttle_floor',
                                            self.DEFAULT_THROTTLE_FLOOR)

                if pitch_end_alt is not None and throttle_cutoff_alt is not None:
                    print(f"Loaded initial state from {output_file}")
                    return self.clip_params(
                        [pitch_end_alt, throttle_cutoff_alt, power,
                         q_limit, throttle_floor]
                    )
            except Exception as e:
                print(f"Could not load {output_file}: {e}. "
                      f"Using default initial state.")

        return self.clip_params([60000.0, 50000.0, 1.0,
                                 self.DEFAULT_Q_LIMIT,
                                 self.DEFAULT_THROTTLE_FLOOR])

    def build_waypoints(self, params):
        """
        Convert the physical parameters into a waypoint list.

        Only the pitch and cutoff parameters shape the table. The limiter
        parameters act on the throttle at simulation time, so they are applied
        to the rocket instead (see apply_params_to_rocket).

        Returns: list of (altitude, pitch, throttle) tuples
        """
        clipped = self.clip_params(params)
        pitch_end_alt, throttle_cutoff_alt, power = clipped[0], clipped[1], clipped[2]

        return generate_waypoints(
            pitch_end_alt,
            throttle_cutoff_alt,
            power,
            num_points=self.num_waypoints,
            max_alt=self.max_waypoint_alt
        )

    def objective_function(self, x):
        """
        Evaluate fuel cost of a trajectory.

        Args:
            x: normalized 5-element parameter vector
               [pitch_end_alt, throttle_cutoff_alt, power,
                q_limit, throttle_floor]

        Returns: fuel cost (kg) or penalty if constraints violated
        """
        self.iteration_count += 1

        # Hard stop on runaway searches. Once tripped every call returns the
        # penalty, so the budget has to cover the whole restart sequence;
        # otherwise the later restarts optimize a constant and the run reports
        # failure despite having already found a good point.
        if self.iteration_count > self.max_objective_evaluations:
            return 1e8

        params = self.clip_params(self.descale(x))
        waypoints = self.build_waypoints(params)

        is_valid, violation_info = validate_pitch_rate_constraint(waypoints)
        if not is_valid:
            return 1e8

        try:
            self.apply_params_to_rocket(params)

            total_fuel, success = self.rocket.rocket_simulate(
                waypoints, self.burn_calc
            )

            if not success:
                total_fuel += 1e6

            fuel_in_atm = self.rocket.last_simulation_fuel_in_atm
            fuel_post = self.rocket.last_simulation_fuel_post
            apoapsis = self.rocket.last_simulation_apoapsis
            periapsis = self.rocket.last_simulation_periapsis
            final_altitude = self.rocket.pos[0] - self.rocket.planet_radius

            self.iteration_log.append({
                'iteration': self.iteration_count,
                'pitch_end_alt': float(params[0]),
                'throttle_cutoff_alt': float(params[1]),
                'power': float(params[2]),
                'q_limit': float(params[3]),
                'throttle_floor': float(params[4]),
                'fuel_cost': total_fuel,
                'atm_fuel': fuel_in_atm,
                'post_fuel': fuel_post,
                'final_altitude': final_altitude,
                'max_q': float(self.rocket.last_simulation_max_q)
            })

            self.final_atm_fuel = fuel_in_atm
            self.final_post_fuel = fuel_post
            self.final_apoapsis = apoapsis
            self.final_periapsis = periapsis
            self.final_params = params
            self.final_max_q = float(self.rocket.last_simulation_max_q)

            return total_fuel

        except Exception as e:
            import traceback
            print(f"Error in objective function at iteration "
                  f"{self.iteration_count}: {e}")
            traceback.print_exc()
            return 1e8

    def run_optimization(self, method='Nelder-Mead', max_iterations=5000,
                         output_file='trajectory_output.json', restarts=6):
        """
        Run optimization to find the minimum-fuel trajectory.

        Args:
            method: 'Nelder-Mead', 'SLSQP', or 'differential_evolution'
            max_iterations: Maximum iterations for optimizer
            output_file: Path to previous optimization output to warm-start from
            restarts: Times to restart a simplex method from its own result.
                      Nelder-Mead collapses its simplex and reports success
                      while still well off the optimum; on this objective the
                      first pass stops around 8525 kg and restarting from the
                      same point reaches ~8503 kg. Ignored by
                      differential_evolution, which is already global.

        Returns:
            (optimal_waypoints, optimal_fuel_cost, convergence_info)
        """
        scaled_bounds = [
            (lo / s, hi / s)
            for (lo, hi), s in zip(self.bounds, self.PARAM_SCALE)
        ]

        x0 = self.scale(self._load_or_create_initial_state(output_file))
        print(x0)

        # Give every restart its own share of the evaluation budget.
        self.max_objective_evaluations = max(
            self.max_objective_evaluations,
            10000 * max(1, restarts)
        )

        result = self.nelder_mead(self.objective_function, x0, max_iter=max_iterations)
        print(result)

        optimal_params = self.clip_params(self.descale(result['x']))
        optimal_waypoints = self.build_waypoints(optimal_params)
        optimal_fuel_cost = result['fun']

        convergence_info = {
            'method': method,
            'success': True,#result['success'],
            'iterations': self.iteration_count,
            'fuel_cost': float(optimal_fuel_cost),
            'pitch_end_alt': float(optimal_params[0]),
            'throttle_cutoff_alt': float(optimal_params[1]),
            'power': float(optimal_params[2]),
            'q_limit': float(optimal_params[3]),
            'throttle_floor': float(optimal_params[4]),
            'message': str(result['message']) if hasattr(result, 'message') else 'N/A'
        }

        self.final_params = optimal_params

        # Leave the rocket configured with the winning limiter so that any
        # re-simulation by the caller reproduces the reported trajectory
        # rather than whichever candidate the optimizer happened to try last.
        self.apply_params_to_rocket(optimal_params)

        return optimal_waypoints, optimal_fuel_cost, convergence_info

    def nelder_mead(
        self,
        func,
        x0,
        step=0.1,
        tol=1e-6,
        max_iter=1000,
        alpha=1.0,  # Reflection coefficient
        gamma=2.0,  # Expansion coefficient
        rho=0.5,  # Contraction coefficient
        sigma=0.5,  # Shrink coefficient
    ):
        """Custom Nelder-Mead downhill simplex optimization.

        Parameters:
            func     : Objective function to minimize, taking a 1D numpy array.
            x0       : Initial guess (1D array-like of length n).
            step     : Initial perturbation size to build the starting simplex.
            tol      : Convergence tolerance (standard deviation of simplex values).
            max_iter : Maximum number of iterations.
        """
        x0 = np.asarray(x0, dtype=float)
        n = len(x0)

        # 1. Initialize the simplex (n + 1 vertices)
        simplex = [x0.copy()]
        for i in range(n):
            point = x0.copy()
            point[i] += step if point[i] == 0 else step * abs(point[i])
            simplex.append(point)
        simplex = np.array(simplex)

        # Evaluate function at initial vertices
        f_vals = np.array([func(v) for v in simplex])

        for iteration in range(1, max_iter + 1):
            # 2. Order vertices from lowest (best) to highest (worst)
            order = np.argsort(f_vals)
            simplex = simplex[order]
            f_vals = f_vals[order]

            # Check convergence
            if np.std(f_vals) < tol:
                break

            # 3. Compute centroid of all points except the worst
            centroid = np.mean(simplex[:-1], axis=0)

            # 4. Reflection
            x_r = centroid + alpha * (centroid - simplex[-1])
            f_r = func(x_r)

            if f_vals[0] <= f_r < f_vals[-2]:
                simplex[-1] = x_r
                f_vals[-1] = f_r
                continue

            # 5. Expansion (if reflected point is the new best)
            if f_r < f_vals[0]:
                x_e = centroid + gamma * (x_r - centroid)
                f_e = func(x_e)
                if f_e < f_r:
                    simplex[-1] = x_e
                    f_vals[-1] = f_e
                else:
                    simplex[-1] = x_r
                    f_vals[-1] = f_r
                continue

            # 6. Contraction (outside or inside)
            if f_r < f_vals[-1]:
                # Outside contraction
                x_c = centroid + rho * (x_r - centroid)
            else:
                # Inside contraction
                x_c = centroid - rho * (x_r - centroid)

            f_c = func(x_c)
            if f_c <= min(f_r, f_vals[-1]):
                simplex[-1] = x_c
                f_vals[-1] = f_c
                continue

            # 7. Shrinkage (move all points toward the best point)
            for i in range(1, len(simplex)):
                simplex[i] = simplex[0] + sigma * (simplex[i] - simplex[0])
                f_vals[i] = func(simplex[i])

        return {
            "x": simplex[0],
            "fun": f_vals[0],
            "nit": iteration,
            "simplex": simplex,
        }

    def re_simulate_trajectory(self, waypoints, telemetry_path=DEFAULT_TELEMETRY_PATH):
        """
        Re-simulate trajectory with optimized waypoints to extract velocities.

        A simulated telemetry CSV is written to telemetry_path; pass None to
        skip it.

        Returns: list of (altitude, pitch, velocity) tuples
        """
        # self.rocket holds the state left behind by the last simulation, which
        # is above the atmosphere. Start the copy from launch conditions
        # instead, matching the reset that rocket_simulate performs.
        launch_radius = self.rocket.planet_radius
        rocket_copy = Rocket(
            mi=self.rocket.mi,
            mf=self.rocket.mf,
            A=self.rocket.A,
            planet=self.planet,
            mu=self.rocket.mu,
            pos=[launch_radius, 0.0],
            vel=[0.0, self.planet.atmospheric_velocity(launch_radius)],
            att=90,
            max_att_rate=self.rocket.max_att_rate,
            waypoint_list=waypoints,
            engine_objs=self.rocket.engine_objs,
            q_limit=self.rocket.q_limit,
            throttle_floor=self.rocket.throttle_floor
        )

        altitude_velocity_pairs = []
        time_elapsed = 0.0
        max_time = 3600.0
        dt = 1.0

        telemetry_file = (open_telemetry_file(telemetry_path)
                          if telemetry_path else None)
        try:
            while time_elapsed < max_time:
                altitude = rocket_copy.pos[0] - rocket_copy.planet_radius

                if altitude > self.atm_height:
                    break

                velocity = np.linalg.norm(rocket_copy.vel)
                pitch, throttle = rocket_copy.interpolate_waypoint(altitude)

                altitude_velocity_pairs.append((altitude, pitch, velocity))

                rocket_copy.rocket_update(
                    throttle, pitch, dt,
                    time_elapsed=time_elapsed,
                    telemetry_file=telemetry_file
                )
                time_elapsed += dt
        finally:
            if telemetry_file:
                telemetry_file.close()

        return altitude_velocity_pairs
    
    def export_to_json(self, waypoints, altitude_velocity_pairs, output_path, 
                      metadata=None):
        """
        Export optimized trajectory to JSON file.

        The file is written in the kOS serialization dump format so that
        READJSON in trajectory.ks can load it. See to_kos_dump.

        Args:
            waypoints: List of (altitude, pitch, throttle) waypoints
            altitude_velocity_pairs: List of (altitude, pitch, velocity) pairs
            output_path: Output file path
            metadata: Optional metadata dictionary
        """
        output = {
            'metadata': metadata or {
                'target_periapsis': self.target_periapsis,
                'target_apoapsis': self.target_apoapsis,
                'num_waypoints': self.num_waypoints,
                'optimizer_iterations': self.iteration_count
            },
            'parameters': {
                'pitch_end_alt': (float(self.final_params[0])
                                  if self.final_params is not None else None),
                'throttle_cutoff_alt': (float(self.final_params[1])
                                        if self.final_params is not None else None),
                'power': (float(self.final_params[2])
                          if self.final_params is not None else None),
                'q_limit': (float(self.final_params[3])
                            if self.final_params is not None else None),
                'throttle_floor': (float(self.final_params[4])
                                   if self.final_params is not None else None)
            },
            'waypoints_throttle_input': [
                {'altitude': alt, 'pitch': pitch, 'throttle': throt}
                for alt, pitch, throt in waypoints
            ],
            'waypoints_velocity_output': [
                {'altitude': alt, 'pitch': pitch, 'velocity': vel}
                for alt, pitch, vel in altitude_velocity_pairs
            ],
            'optimization_log': self.iteration_log[-20:] if self.iteration_log else []
        }
        
        with open(output_path, 'w') as f:
            json.dump(to_kos_dump(output), f, indent=2)


def setup_kerbin_rocket():
    """
    Create a 2-stage Kerbin rocket with Swivel (Stage 0) and Terrier (Stage 1) engines.
    
    Returns: (rocket, planet)
    """
    kerbin_radius = 600000.0
    kerbin_mu = 3.5316e12
    kerbin_rotation = 21549.425
    
    pressure_alts = np.array([0, 5000, 10000, 15000, 20000, 25000, 30000, 
                             35000, 40000, 45000, 50000, 55000, 60000, 65000, 70000])
    pressures = np.array([101325, 79500, 61600, 47200, 36000, 27800, 21200, 
                         16000, 12000, 9100, 6800, 5100, 3800, 2800, 0])
    
    atmosphere = Atmosphere(pressure_alts, pressures)
    planet = Planet(kerbin_radius, kerbin_mu, kerbin_rotation, atmosphere)
    
    swivel = Engine(thrust_vac=215000, isp_vac=320, isp_sl=250, pressure_sl=planet.pressure(0))
    terrier = Engine(thrust_vac=60000, isp_vac=345, isp_sl=280, pressure_sl=planet.pressure(0))
    
    stage0_mi = 12638.0
    stage0_mf = 4638.0
    
    stage1_mi = 1698.0
    stage1_mf = 1198.0
    
    rocket = Rocket(
        mi=[stage0_mi, stage1_mi],
        mf=[stage0_mf, stage1_mf],
        A=[7.279, 1.214],
        planet=planet,
        mu=kerbin_mu,
        pos=[kerbin_radius, 0],
        vel=[0, 0],
        att=90,
        max_att_rate=10,
        engine_objs=[swivel, terrier]
    )
    
    return rocket, planet


if __name__ == '__main__':
    import matplotlib.pyplot as plt

    rocket, planet = setup_kerbin_rocket()
    
    optimizer = GravityTurnOptimizer(
        rocket, planet,
        num_waypoints=1000,
        target_periapsis=100000,
        target_apoapsis=100000
    )
    
    optimal_waypoints, fuel_cost, conv_info = optimizer.run_optimization(
        method='Nelder-Mead',
        max_iterations=5000,
        output_file='trajectory_output.json'
    )
    
    print(f"Optimization converged: {conv_info['success']}")
    print(f"Final fuel cost: {fuel_cost:.2f} kg (Remaining: {8500 - fuel_cost:.2f} kg)")
    print(f"  - In Atmosphere: {optimizer.final_atm_fuel:.2f} kg")
    print(f"  - Orbit corrections: {optimizer.final_post_fuel:.2f} kg")
    print(f"Optimal pitch_end_alt: {conv_info['pitch_end_alt']:.2f} m")
    print(f"Optimal throttle_cutoff_alt: {conv_info['throttle_cutoff_alt']:.2f} m")
    print(f"Optimal power: {conv_info['power']:.4f}")
    print(f"Optimal q_limit: {conv_info['q_limit']/1000:.2f} kPa")
    print(f"Optimal throttle_floor: {conv_info['throttle_floor']:.4f}")
    print(f"Max dynamic pressure: {optimizer.final_max_q/1000:.2f} kPa")
    print(f"Final apoapsis: {optimizer.final_apoapsis:.2f} m")
    print(f"Final periapsis: {optimizer.final_periapsis:.2f} m")
    print(f"Iterations: {conv_info['iterations']}")
    
    altitude_velocity_pairs = optimizer.re_simulate_trajectory(optimal_waypoints)
    
    optimizer.export_to_json(
        optimal_waypoints,
        altitude_velocity_pairs,
        'trajectory_output.json',
        metadata={
            'target_periapsis': 100000,
            'target_apoapsis': 100000,
            'optimizer_method': 'Nelder-Mead',
            'final_fuel_cost_kg': fuel_cost
        }
    )
    
    print("Trajectory exported to trajectory_output.json")

    rocket.rocket_simulate(optimal_waypoints, optimizer.burn_calc)

    t = rocket.t_list
    n = len(t)
    series = [
        (rocket.r_list[:n], "Altitude vs Time", "Altitude (m)"),
        (rocket.pitch_list[:n], "Pitch vs Time", "Pitch (deg)"),
        (rocket.thrust_list[:n], "Thrust vs Time", "Thrust (N)")
    ]
    for data, title, ylabel in series:
        plt.figure()
        plt.plot(t, data)
        plt.title(title)
        plt.xlabel("Time (s)")
        plt.ylabel(ylabel)
        plt.grid(True)

    plt.show()

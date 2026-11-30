import numpy as np
import json
from scipy.optimize import minimize, differential_evolution
from rocket_model import Engine, Rocket, validate_pitch_rate_constraint
from planet_model import Atmosphere, Planet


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
        print(f"First burn dv {dv1}")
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
            print(f"Second burn dv {dv2}")
            total_delta_v += dv2
            fuel_used += self._consume_fuel(rocket, dv2)
            rocket.vel[0] = 0
            rocket.vel[1] = self.vis_viva(burn_loc, a_target)
            rocket.pos[0] = burn_loc
            apoapsis, periapsis, _ = rocket.calculate_orbital_elements(rocket.pos[0])
        else:
            print("Second burn not needed")
        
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
            print(f"Stage dv {current_stage_dv}")
            
            if current_stage_dv >= remaining_dv:
                mass_ratio = np.exp(-remaining_dv / (isp * self.G0))
                fuel = rocket.mass * (1.0 - mass_ratio)
                rocket.mass -= fuel
                fuel_consumed += fuel
                remaining_dv = 0.0
                print(f"Stage has enough fuel for burn")
                break
            else:
                fuel = rocket.mass - rocket.mf[current_stage]
                rocket.mass = rocket.mf[current_stage]
                fuel_consumed += fuel
                remaining_dv -= current_stage_dv
                
                rocket.stage += 1
                if rocket.stage <= rocket.last_stage:
                    rocket.mass = rocket.mi[rocket.stage]
        print(fuel_consumed)
        if remaining_dv > 1e-3:
            fuel_estimate = self._estimate_additional_fuel(rocket, remaining_dv)
            fuel_consumed += fuel_estimate
            print(f"Consumed {fuel_consumed}, Extra {fuel_estimate}")
        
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


class GravityTurnOptimizer:
    """
    Optimizes gravity-turn trajectory to minimize propellant consumption.
    """
    
    def __init__(self, rocket, planet, num_waypoints=10, 
                 target_periapsis=100000, target_apoapsis=100000):
        """
        Args:
            rocket: Rocket object (2-stage)
            planet: Planet object
            num_waypoints: Number of waypoints to optimize
            target_periapsis: Target periapsis altitude (m)
            target_apoapsis: Target apoapsis altitude (m)
        """
        self.rocket = rocket
        self.planet = planet
        self.num_waypoints = num_waypoints
        self.target_periapsis = target_periapsis
        self.target_apoapsis = target_apoapsis
        
        self.atm_height = 70000.0
        
        self.iteration_count = 0
        self.iteration_log = []
        self.final_atm_fuel = 0.0
        self.final_post_fuel = 0.0
        self.final_apoapsis = 0.0
        self.final_periapsis = 0.0
        
        self.burn_calc = PostAtmosphericBurnCalculator(
            planet, target_periapsis, target_apoapsis
        )
    
    def _load_or_create_initial_state(self, output_file, num_waypoints):
        """
        Load previous optimization result if it exists, otherwise create default.
        
        Args:
            output_file: Path to trajectory_output.json
            num_waypoints: Number of waypoints
        
        Returns:
            1D array of initial state [altitudes, pitches, throttles]
        """
        import os
        
        if os.path.exists(output_file):
            try:
                with open(output_file, 'r') as f:
                    data = json.load(f)
                
                waypoints = data.get('waypoints_throttle_input', [])
                if waypoints and len(waypoints) == num_waypoints:
                    altitudes = [wp['altitude'] for wp in waypoints]
                    pitches = [wp['pitch'] for wp in waypoints]
                    throttles = [wp['throttle'] for wp in waypoints]
                    
                    x0 = np.concatenate([altitudes, pitches, throttles])
                    print(f"Loaded initial state from {output_file}")
                    return x0
            except Exception as e:
                print(f"Could not load {output_file}: {e}. Using default initial state.")
        
        return np.concatenate([
            np.linspace(0, self.atm_height, num_waypoints),
            np.linspace(90, 0, num_waypoints),
            np.ones(num_waypoints) * 0.8
        ])
    
    def unflatten_variables(self, x):
        """
        Convert 1D optimization array to waypoint list.
        
        x format: [alt_1, ..., alt_N, pitch_1, ..., pitch_N, throttle_1, ..., throttle_N]
        
        Returns: list of (altitude, pitch, throttle) tuples
        """
        n = self.num_waypoints
        
        if len(x) < 3 * n:
            raise ValueError(f"Input array has {len(x)} elements, expected {3*n} for {n} waypoints")
        
        altitudes = x[:n]
        pitches = x[n:2*n]
        throttles = x[2*n:3*n]
        
        altitudes = np.sort(np.clip(altitudes, 0, self.atm_height))
        pitches = np.clip(pitches, 0, 90)
        throttles = np.clip(throttles, 0, 1)
        
        waypoints = [(alt, pitch, throttle) 
                    for alt, pitch, throttle in zip(altitudes, pitches, throttles)]
        
        if len(waypoints) != n:
            raise ValueError(f"Created {len(waypoints)} waypoints instead of {n}")
        
        for i, wp in enumerate(waypoints):
            if len(wp) != 3:
                raise ValueError(f"Waypoint {i} has {len(wp)} elements instead of 3: {wp}")
        
        return waypoints
    
    def objective_function(self, x):
        """
        Evaluate fuel cost of a trajectory.
        
        Returns: fuel cost (kg) or penalty if constraints violated
        """
        self.iteration_count += 1
        
        if self.iteration_count > 10000:
            return 1e8
        
        waypoints = self.unflatten_variables(x)
        
        is_valid, violation_info = validate_pitch_rate_constraint(waypoints)
        if not is_valid:
            return 1e8
        
        try:
            total_fuel, success = self.rocket.rocket_simulate(waypoints, self.burn_calc)
            
            if not success:
                total_fuel += 1e6
            
            fuel_in_atm = self.rocket.last_simulation_fuel_in_atm
            fuel_post = self.rocket.last_simulation_fuel_post
            apoapsis = self.rocket.last_simulation_apoapsis
            periapsis = self.rocket.last_simulation_periapsis
            final_altitude = self.rocket.pos[0] - self.rocket.planet_radius
            
            self.iteration_log.append({
                'iteration': self.iteration_count,
                'fuel_cost': total_fuel,
                'atm_fuel': fuel_in_atm,
                'post_fuel': fuel_post,
                'final_altitude': final_altitude
            })
            
            self.final_atm_fuel = fuel_in_atm
            self.final_post_fuel = fuel_post
            self.final_apoapsis = apoapsis
            self.final_periapsis = periapsis
            
            return total_fuel
        
        except Exception as e:
            import traceback
            print(f"Error in objective function at iteration {self.iteration_count}: {e}")
            traceback.print_exc()
            return 1e8
    
    def run_optimization(self, method='Nelder-Mead', max_iterations=5000, output_file='trajectory_output.json'):
        """
        Run optimization to find minimum-fuel trajectory.
        
        Args:
            method: 'Nelder-Mead', 'SLSQP', or 'differential_evolution'
            max_iterations: Maximum iterations for optimizer
            output_file: Path to previous optimization output to warm-start from
        
        Returns:
            (optimal_waypoints, optimal_fuel_cost, convergence_info)
        """
        n = self.num_waypoints
        
        x0 = self._load_or_create_initial_state(output_file, n)
        
        bounds = [(0, self.atm_height)] * n + [(0, 90)] * n + [(0, 1)] * n
        
        if method == 'differential_evolution':
            result = differential_evolution(
                self.objective_function,
                bounds,
                maxiter=max_iterations,
                seed=42,
                workers=1,
                atol=1e-3,
                tol=1e-3
            )
        else:
            result = minimize(
                self.objective_function,
                x0,
                method=method,
                options={'maxiter': max_iterations, 'xatol': 1e-3, 'ftol': 1e-3}
            )
        
        optimal_waypoints = self.unflatten_variables(result.x)
        optimal_fuel_cost = result.fun
        
        convergence_info = {
            'method': method,
            'success': result.success,
            'iterations': self.iteration_count,
            'fuel_cost': float(optimal_fuel_cost),
            'message': str(result.message) if hasattr(result, 'message') else 'N/A'
        }
        
        return optimal_waypoints, optimal_fuel_cost, convergence_info
    
    def re_simulate_trajectory(self, waypoints):
        """
        Re-simulate trajectory with optimized waypoints to extract velocities.
        
        Returns: list of (altitude, pitch, velocity) tuples
        """
        rocket_copy = Rocket(
            mi=self.rocket.mi,
            mf=self.rocket.mf,
            A=self.rocket.A,
            planet=self.planet,
            mu=self.rocket.mu,
            pos=self.rocket.pos.copy(),
            vel=self.rocket.vel.copy(),
            att=self.rocket.att,
            max_att_rate=self.rocket.max_att_rate,
            waypoint_list=waypoints,
            engine_objs=self.rocket.engine_objs
        )
        
        altitude_velocity_pairs = []
        time_elapsed = 0.0
        max_time = 3600.0
        dt = 1.0
        
        while time_elapsed < max_time:
            altitude = rocket_copy.pos[0] - rocket_copy.planet_radius
            
            if altitude > self.atm_height:
                break
            
            velocity = np.linalg.norm(rocket_copy.vel)
            pitch, throttle = rocket_copy.interpolate_waypoint(altitude)
            
            altitude_velocity_pairs.append((altitude, pitch, velocity))
            
            rocket_copy.rocket_update(throttle, pitch, dt)
            time_elapsed += dt
        
        return altitude_velocity_pairs
    
    def export_to_json(self, waypoints, altitude_velocity_pairs, output_path, 
                      metadata=None):
        """
        Export optimized trajectory to JSON file.
        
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
            json.dump(output, f, indent=2)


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
        A=[1.0, 0.5],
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
    rocket, planet = setup_kerbin_rocket()
    
    optimizer = GravityTurnOptimizer(
        rocket, planet,
        num_waypoints=8,
        target_periapsis=100000,
        target_apoapsis=100000
    )
    
    optimal_waypoints, fuel_cost, conv_info = optimizer.run_optimization(
        method='Nelder-Mead',
        max_iterations=5000,
        output_file='trajectory_output.json'
    )
    
    print(f"Optimization converged: {conv_info['success']}")
    print(f"Final fuel cost (Initial: {fuel_cost:.2f} kg)")
    print(f"  - In Atmosphere: {optimizer.final_atm_fuel:.2f} kg")
    print(f"  - Orbit corrections: {optimizer.final_post_fuel:.2f} kg")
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

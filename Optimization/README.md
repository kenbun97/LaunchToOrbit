# Rocket Gravity-Turn Optimizer

This module implements a trajectory optimizer that finds the minimum-fuel gravity-turn profile for a 2-stage rocket reaching a 100 km circular orbit around Kerbin.

## Overview

The optimizer takes a waypoint-based approach where each waypoint defines:
- **Altitude** (m): 0 to 70,000 m
- **Pitch angle** (degrees): 0 (horizontal) to 90 (vertical)
- **Throttle** (0-1): Engine thrust level

During atmospheric flight, pitch and throttle are linearly interpolated between waypoints. After exiting the atmosphere (>70 km altitude), post-atmospheric burns are calculated analytically using the Vis-Viva equation and ideal rocket equation.

## Key Features

1. **Gravity Turn Simulation** (`rocket_model.py`):
   - 2D polar coordinate dynamics
   - Realistic atmospheric drag and pressure effects
   - Automatic staging when fuel depletes
   - Waypoint interpolation for guidance

2. **Post-Atmospheric Burn Calculator** (`optimization.py`):
   - Vis-Viva equation for delta-V calculation
   - Ideal rocket equation for propellant mass
   - Two-burn sequence: apoapsis raise, then circularize

3. **Constraint Handling**:
   - **Pitch-rate**: ±5 degrees per 500 m altitude gain
   - **Throttle bounds**: 0 to 1
   - **Altitude bounds**: 0 to 70,000 m
   - **Orbit target**: periapsis ≥ 100 km, apoapsis ≥ 100 km

4. **Optimization**:
   - `scipy.optimize.minimize` with Nelder-Mead or SLSQP
   - Alternative: `differential_evolution` for more global search
   - Objective: minimize total propellant consumed

5. **Output Export**:
   - JSON format with throttle waypoints (optimizer input)
   - JSON format with velocity waypoints (KSP autopilot output)
   - Optimization metadata and iteration history

## Files

- **`rocket_model.py`**: Core dynamics simulator
  - `Engine`: KSP engine model with ISP interpolation
  - `Rocket`: 2-stage rocket with polar coordinate dynamics
  - `validate_pitch_rate_constraint()`: Constraint checker

- **`planet_model.py`**: Planet and atmosphere models
  - `Atmosphere`: Pressure/density lookup with 70 km boundary
  - `Planet`: Gravity and atmospheric properties

- **`optimization.py`**: Optimizer and utilities
  - `PostAtmosphericBurnCalculator`: Burn dynamics
  - `GravityTurnOptimizer`: Main optimization loop
  - `setup_kerbin_rocket()`: Pre-configured 2-stage rocket

## Usage

### Basic Optimization

```python
from optimization import GravityTurnOptimizer, setup_kerbin_rocket

# Create rocket and planet models
rocket, planet = setup_kerbin_rocket()

# Create optimizer with 8 waypoints
optimizer = GravityTurnOptimizer(
    rocket, planet,
    num_waypoints=8,
    target_periapsis=100000,
    target_apoapsis=100000
)

# Run optimization
waypoints, fuel_cost, convergence_info = optimizer.run_optimization(
    method='Nelder-Mead',
    max_iterations=1000
)

print(f"Optimal fuel cost: {fuel_cost:.2f} kg")
print(f"Converged: {convergence_info['success']}")
```

### Export to JSON

```python
# Re-simulate to extract velocities
altitude_velocity_pairs = optimizer.re_simulate_trajectory(waypoints)

# Export for KSP autopilot
optimizer.export_to_json(
    waypoints,
    altitude_velocity_pairs,
    'trajectory.json',
    metadata={'mission': 'Kerbin 100km orbit'}
)
```

### Direct Rocket Simulation

```python
from rocket_model import Rocket, Engine
from planet_model import Planet, Atmosphere

# Create rocket with waypoints
waypoints = [(0, 90, 1.0), (35000, 45, 1.0), (70000, 0, 0.5)]
rocket = Rocket(..., waypoint_list=waypoints)

# Simulate to atmosphere exit
alt, vel, mass, orbital_elem = rocket.simulate_to_exit(dt=1.0)
apoapsis, periapsis, ecc, r, v_total = orbital_elem
```

## Configuration

Edit `setup_kerbin_rocket()` in `optimization.py` to customize:
- Rocket masses (`mi`, `mf`)
- Engine specifications (thrust, ISP)
- Planet parameters (radius, gravity)
- Atmosphere profile

## Algorithm

### Optimization Loop

1. **Unflatten** optimization vector `x` into waypoint list
2. **Validate** pitch-rate constraints
3. **Simulate** gravity turn from surface to 70 km altitude
4. **Calculate** post-atmospheric burns analytically
5. **Return** total fuel cost (or penalty if constraints violated)
6. **Repeat** until convergence

### Burn Calculations

- **Burn 1 (Apoapsis Raise)**: Hohmann transfer from current orbit to target altitude
- **Burn 2 (Circularize)**: Raise periapsis to match apoapsis at target altitude

## Validation

Run `test_optimizer.py` for a quick validation:
```bash
python test_optimizer.py
```

Output includes:
- Optimization convergence status
- Fuel cost breakdown (atmospheric vs. post-atmospheric)
- Waypoint profiles
- Sample trajectory points
- JSON export

## Limitations & Future Work

1. **Gravity-turn only**: No coasting phases or complex maneuvers
2. **Linear interpolation**: Waypoint transitions are piecewise linear
3. **No inclination**: Assumes equatorial orbit only
4. **Constant temperature**: Atmosphere uses fixed temperature profile
5. **No rotation**: Doesn't account for Kerbin's rotation benefits

## Dependencies

- `numpy`: Numerical computing
- `scipy`: Optimization algorithms
- `json`: File I/O

## Notes

- Optimal solutions typically use full throttle early and reduce throttle late in flight
- 8-10 waypoints usually provides good convergence without excessive computation
- Pitch-rate constraint (±5°/500m) prevents unrealistic maneuvers but can be adjusted
- Post-atmospheric calculations assume no atmospheric drag after 70 km

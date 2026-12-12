import matplotlib.pyplot as plt
import numpy as np

from optimization import (
    PostAtmosphericBurnCalculator,
    generate_waypoints,
    setup_kerbin_rocket,
)


def main():
    rocket, planet = setup_kerbin_rocket()

    burn_calc = PostAtmosphericBurnCalculator(
        planet,
        target_periapsis=100000,
        target_apoapsis=100000,
    )

    throttle_cutoff_alt = 70000.0
    power = 1.0
    pitch_end_alts = np.arange(30000.0, 70001.0, 5000.0)

    total_fuels = []
    atm_fuels = []
    post_fuels = []
    successes = []

    for pitch_end_alt in pitch_end_alts:
        waypoints = generate_waypoints(
            pitch_end_alt=pitch_end_alt,
            throttle_cutoff_alt=throttle_cutoff_alt,
            power=power,
            num_points=1000,
            max_alt=60000.0,
        )

        total_fuel, success = rocket.rocket_simulate(waypoints, burn_calc)

        total_fuels.append(total_fuel)
        atm_fuels.append(rocket.last_simulation_fuel_in_atm)
        post_fuels.append(rocket.last_simulation_fuel_post)
        successes.append(success)

        print(
            f"pitch_end_alt={pitch_end_alt/1000:5.1f} km | "
            f"total={total_fuel:8.2f} kg | "
            f"atm={rocket.last_simulation_fuel_in_atm:8.2f} kg | "
            f"post={rocket.last_simulation_fuel_post:8.2f} kg | "
            f"apo={rocket.last_simulation_apoapsis/1000:7.2f} km | "
            f"peri={rocket.last_simulation_periapsis/1000:7.2f} km | "
            f"orbit={'YES' if success else 'NO'}"
        )

    pitch_end_km = pitch_end_alts / 1000.0

    fig, ax = plt.subplots(figsize=(10, 6))
    ax.plot(pitch_end_km, total_fuels, marker='o', linewidth=2, label='Total fuel')
    ax.plot(pitch_end_km, atm_fuels, marker='s', linestyle='--', label='Atmospheric fuel')
    ax.plot(pitch_end_km, post_fuels, marker='^', linestyle='--', label='Post-atmospheric fuel')

    for x, y, ok in zip(pitch_end_km, total_fuels, successes):
        if not ok:
            ax.annotate(
                'no orbit',
                xy=(x, y),
                xytext=(0, 8),
                textcoords='offset points',
                ha='center',
                color='red',
                fontsize=8,
            )

    ax.set_xlabel('Pitch End Altitude (km)')
    ax.set_ylabel('Fuel Used (kg)')
    ax.set_title(
        f'Fuel vs Pitch End Altitude\n'
        f'(throttle_cutoff={throttle_cutoff_alt/1000:.0f} km, power={power})'
    )
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()

    plt.show()


if __name__ == '__main__':
    main()

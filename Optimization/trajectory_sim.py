if __name__ == '__main__':
    from optimization import PostAtmosphericBurnCalculator, setup_kerbin_rocket
    import matplotlib.pyplot as plt

    def waypoints():
        wps = []
        numPts = 1000
        max_alt = 60000
        for i in range(0,numPts+1):
            alt = max_alt * i / numPts
            pit = -90/max_alt * i + 90
            if(i < 500):
                throt = 1
            else:
                throt = 0
            wps.append((alt,pit,throt))
        return wps
    
    target_periapsis = 70000
    target_apoapsis = 70000
    rocket, planet = setup_kerbin_rocket()

    test_waypoints = waypoints()
    burn_calc = PostAtmosphericBurnCalculator(planet, target_periapsis, target_apoapsis)
    total_fuel, success = rocket.rocket_simulate(test_waypoints, burn_calc)


    
    print("\n=== Final Orbit Parameters ===")
    print(f"Apoapsis: {rocket.last_simulation_apoapsis:,.2f} m")
    print(f"Periapsis: {rocket.last_simulation_periapsis:,.2f} m")
    print(f"Fuel burned in atmosphere: {rocket.last_simulation_fuel_in_atm:,.2f} kg")
    print(f"Fuel used in post-atmospheric burns: {rocket.last_simulation_fuel_post:,.2f} kg")
    print(f"Total fuel used: {total_fuel:,.2f} kg")
    print(f"Target orbit achieved: {success}")
    print("============================\n")

    t = rocket.t_list
    n = len(t)
    series = [
        (rocket.r_list[:n], "Altitude vs Time", "Altitude (m)"),
        (rocket.theta_list[:n], "Angular Position (p[1]) vs Time", "Angular position theta (rad)"),
        (rocket.v0_list[:n], "Radial Velocity (v[0]) vs Time", "Radial velocity vr (m/s)"),
        (rocket.v1_list[:n], "Tangential Velocity (v[1]) vs Time", "Tangential velocity vt (m/s)"),
    ]

    for data, title, ylabel in series:
        plt.figure()
        plt.plot(t, data)
        plt.title(title)
        plt.xlabel("Time (s)")
        plt.ylabel(ylabel)
        plt.grid(True)

    plt.show()


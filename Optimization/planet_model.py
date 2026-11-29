import numpy as np
from math import pi


class Atmosphere:
    """
    Atmospheric model.

    Uses a pressure lookup table and the ideal gas law
    to estimate atmospheric density.
    """

    def __init__(self,pressure_altitudes,pressures,temperature=288.15,specific_gas_constant=287.05,height=70000):
        self.pressure_altitudes = np.asarray(pressure_altitudes, dtype=float)
        self.pressures = np.asarray(pressures, dtype=float)
        self.temperature = temperature
        self.Rs = specific_gas_constant
        self.height = height

    def pressure(self, altitude):
        """
        Atmospheric pressure (Pa).
        """
        if altitude < 0:
            altitude = 0
        if altitude >= self.height:
            return 0.0
        return np.interp(altitude,self.pressure_altitudes,self.pressures)

    def density(self, altitude):
        """
        Atmospheric density (kg/m^3).
        """
        P = self.pressure(altitude)
        return P / (self.Rs * self.temperature)

    def temperature_at(self, altitude):
        """
        Atmospheric temperature (K).
        Currently assumes constant temperature.
        """
        if altitude >= self.height:
            return 0.0
        return self.temperature


class Planet:
    """
    Planetary environment model.

    Parameters:
        radius       : Mean planetary radius (m)
        mu           : Gravitational parameter (m^3/s^2)
        rotation     : Sidereal rotation period (s)
        atmosphere   : Atmosphere object or None
    """
    def __init__(self,radius,mu,rotation,atmosphere=None):
        self.radius = radius
        self.mu = mu
        self.rotation = rotation
        # Angular velocity (rad/s)
        self.rotation_rate = (2 * pi / rotation if rotation > 0 else 0)
        self.atmosphere = atmosphere

    def gravity(self, r):
        """
        Gravitational acceleration (m/s^2).
        """
        return self.mu / r**2

    def pressure(self, altitude):
        """
        Atmospheric pressure (Pa).
        """
        if self.atmosphere is None:
            return 0.0
        return self.atmosphere.pressure(altitude)

    def density(self, altitude):
        """
        Atmospheric density (kg/m^3).
        """
        if self.atmosphere is None:
            return 0.0
        return self.atmosphere.density(altitude)

    def temperature(self, altitude):
        """
        Atmospheric temperature (K).
        """
        if self.atmosphere is None:
            return 0.0
        return self.atmosphere.temperature_at(altitude)

    def atmospheric_velocity(self, r):
        """
        Tangential atmospheric velocity (m/s).

        Assumes a spherical planet with an atmosphere
        rotating at the planetary rotation rate.
        """
        return self.rotation_rate * r
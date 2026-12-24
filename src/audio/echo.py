"""Removes DEUS's own voice from the microphone.

The page knows exactly what it plays, so an adaptive filter can learn how the room
changes that sound and subtract it. Unlike a browser's echo removal, this leaves the
user's words alone when both talk at once. It is a partitioned block Kalman filter in
the frequency domain, which slows its own learning while the user speaks.
"""

import numpy as np

_PARTITIONS = 10  # Blocks of 32 ms: the sound card's delay and the room's echo.
_KEEP = 0.9995  # How steady the room is.
_ROUNDS = 3  # Learning several times from each block makes the start much faster.
_UNSURE = 10.0


class EchoCanceller:
    def __init__(self, size: int):
        bins = size + 1
        self._size = size
        self._spectra = np.zeros((_PARTITIONS, bins), complex)
        self._filter = np.zeros((_PARTITIONS, bins), complex)
        self._doubt = np.empty((_PARTITIONS, bins))
        self._other = np.full(bins, 1e-2)  # Power of everything that is not the echo.
        self.restart()

    def restart(self) -> None:
        """Start a new recording. Its delay may differ, so everything is learned again quickly."""
        self._played = np.zeros(self._size)
        self._spectra[:] = 0
        self._doubt[:] = _UNSURE

    def process(self, heard: np.ndarray, played: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Returns what is left of heard, and the echo that was removed. Samples are -1 to 1."""
        size = self._size
        self._spectra = np.roll(self._spectra, 1, axis=0)
        self._spectra[0] = np.fft.rfft(np.concatenate([self._played, played]))
        self._played = played
        power = np.abs(self._spectra) ** 2
        for round_ in range(_ROUNDS):
            left = heard - self._echo()
            error = np.fft.rfft(np.concatenate([np.zeros(size), left]))
            if not round_:
                self._other = 0.8 * self._other + 0.2 * np.abs(error) ** 2
            step = self._doubt / ((power * self._doubt).sum(0) + 2 * self._other + 1e-9)
            change = np.fft.irfft(step * self._spectra.conj() * error, axis=1)
            change[:, size:] = 0
            self._filter += np.fft.rfft(change, axis=1)
            self._doubt *= 1 - 0.5 * step * power
        self._filter *= _KEEP
        self._doubt = _KEEP ** 2 * self._doubt + (1 - _KEEP ** 2) * np.abs(self._filter) ** 2 + 1e-9
        echo = self._echo()
        return heard - echo, echo

    def _echo(self) -> np.ndarray:
        return np.fft.irfft((self._spectra * self._filter).sum(0))[self._size:]

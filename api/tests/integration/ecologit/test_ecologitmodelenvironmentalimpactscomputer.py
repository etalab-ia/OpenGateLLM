from types import SimpleNamespace

import pytest

from api.domain.provider.entities import HostingZone
from api.domain.usage.entities import EnvironmentalImpacts
from api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer import EcologitModelEnvironmentalImpactsComputer


@pytest.fixture
def computer():
    return EcologitModelEnvironmentalImpactsComputer()


class TestEcologitModelEnvironmentalImpactsComputer:
    def test_returns_zero_impacts_when_model_active_params_is_zero(self, computer):
        # Act
        result = computer.compute(
            model_active_params=0,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result == EnvironmentalImpacts(kWh=0.0, kgCO2eq=0.0)

    def test_returns_zero_impacts_when_model_total_params_is_zero(self, computer):
        # Act
        result = computer.compute(
            model_active_params=7,
            model_total_params=0,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result == EnvironmentalImpacts(kWh=0.0, kgCO2eq=0.0)

    def test_returns_zero_impacts_when_completion_tokens_is_zero(self, computer):
        # Act
        result = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=0,
            request_latency=12000,
        )

        # Assert
        assert result == EnvironmentalImpacts(kWh=0.0, kgCO2eq=0.0)

    def test_computes_impacts_when_all_params_are_valid(self, computer):
        # Act
        result = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result.kWh > 0
        assert result.kgCO2eq > 0

    def test_model_zone_is_taken_to_compute_impacts(self, computer):
        # Act
        result_wor = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )
        result_fra = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.FRA,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result_wor.kWh != result_fra.kWh or result_wor.kgCO2eq != result_fra.kgCO2eq

    def test_completion_tokens_is_taken_to_compute_impacts(self, computer):
        # Act
        result_low = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=100,
            request_latency=12000,
        )
        result_high = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result_high.kWh > result_low.kWh
        assert result_high.kgCO2eq > result_low.kgCO2eq

    def test_returns_zero_when_energy_or_gwp_values_are_none(self, computer, mocker):
        # Arrange
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.electricity_mixes.find_electricity_mix",
            return_value=SimpleNamespace(adpe=1, pe=2, gwp=3, wue=4),
        )
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.compute_llm_impacts",
            return_value=SimpleNamespace(energy=SimpleNamespace(value=None), gwp=SimpleNamespace(value=None)),
        )

        # Act
        result = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result == EnvironmentalImpacts(kWh=0.0, kgCO2eq=0.0)

    def test_should_round_impacts_to_eight_decimals_when_values_have_more_digits(self, computer, mocker):
        # Arrange
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.electricity_mixes.find_electricity_mix",
            return_value=SimpleNamespace(adpe=1, pe=2, gwp=3, wue=4),
        )
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.compute_llm_impacts",
            return_value=SimpleNamespace(energy=SimpleNamespace(value=1.234567891234), gwp=SimpleNamespace(value=0.000123456789)),
        )

        # Act
        result = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result == EnvironmentalImpacts(kWh=1.23456789, kgCO2eq=0.00012346)

    def test_should_keep_small_nonzero_impacts_when_they_fit_in_eight_decimals(self, computer, mocker):
        # Arrange
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.electricity_mixes.find_electricity_mix",
            return_value=SimpleNamespace(adpe=1, pe=2, gwp=3, wue=4),
        )
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.compute_llm_impacts",
            return_value=SimpleNamespace(energy=SimpleNamespace(value=3.4e-7), gwp=SimpleNamespace(value=5e-8)),
        )

        # Act
        result = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result == EnvironmentalImpacts(kWh=3.4e-7, kgCO2eq=5e-8)

    def test_should_round_to_zero_when_impacts_are_below_eight_decimals(self, computer, mocker):
        # Arrange
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.electricity_mixes.find_electricity_mix",
            return_value=SimpleNamespace(adpe=1, pe=2, gwp=3, wue=4),
        )
        mocker.patch(
            "api.infrastructure.ecologit._ecologitmodelenvironmentalimpactscomputer.compute_llm_impacts",
            return_value=SimpleNamespace(energy=SimpleNamespace(value=1.2e-9), gwp=SimpleNamespace(value=4e-10)),
        )

        # Act
        result = computer.compute(
            model_active_params=7,
            model_total_params=7,
            model_zone=HostingZone.WOR,
            completion_tokens=1000,
            request_latency=12000,
        )

        # Assert
        assert result == EnvironmentalImpacts(kWh=0.0, kgCO2eq=0.0)

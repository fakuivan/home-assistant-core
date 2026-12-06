"""Test ESPHome sub-device availability."""

from aioesphomeapi import (
    APIClient,
    APIVersion,
    BinarySensorInfo,
    BinarySensorState,
    ButtonInfo,
    DeviceState,
    SubDeviceInfo,
)
import pytest

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from .conftest import MockESPHomeDeviceType


async def test_sub_device_availability_only_affects_its_entities(
    hass: HomeAssistant,
    mock_client: APIClient,
    mock_esphome_device: MockESPHomeDeviceType,
) -> None:
    """Test a sub-device availability update is scoped by device id."""
    mock_device = await mock_esphome_device(
        mock_client=mock_client,
        device_info={
            "devices": [
                SubDeviceInfo(device_id=1, name="Sub Device 1"),
                SubDeviceInfo(device_id=2, name="Sub Device 2"),
            ]
        },
        entity_info=[
            BinarySensorInfo(key=1, name="Main", device_id=0),
            BinarySensorInfo(key=1, name="Motion", device_id=1),
            BinarySensorInfo(key=1, name="Motion", device_id=2),
        ],
        states=[
            BinarySensorState(key=1, state=True, device_id=0),
            BinarySensorState(key=1, state=True, device_id=1),
            BinarySensorState(key=1, state=True, device_id=2),
        ],
    )

    mock_device.set_device_state(DeviceState(device_id=1, available=False))
    await hass.async_block_till_done()

    assert hass.states.is_state("binary_sensor.test_main", STATE_ON)
    assert hass.states.is_state("binary_sensor.sub_device_1_motion", STATE_UNAVAILABLE)
    assert hass.states.is_state("binary_sensor.sub_device_2_motion", STATE_ON)

    mock_device.set_device_state(DeviceState(device_id=1, available=True))
    await hass.async_block_till_done()

    assert hass.states.is_state("binary_sensor.sub_device_1_motion", STATE_ON)

    # Id 0 is the main device, which an availability update never hides
    mock_device.set_device_state(DeviceState(device_id=0, available=False))
    await hass.async_block_till_done()

    assert hass.states.is_state("binary_sensor.test_main", STATE_ON)


@pytest.mark.parametrize(
    ("reconnect_api_version", "state_after_reconnect"),
    [
        pytest.param(APIVersion(1, 21), STATE_UNAVAILABLE, id="supported"),
        pytest.param(APIVersion(1, 20), STATE_ON, id="downgraded"),
    ],
)
async def test_sub_device_availability_after_reconnect(
    hass: HomeAssistant,
    mock_client: APIClient,
    mock_esphome_device: MockESPHomeDeviceType,
    reconnect_api_version: APIVersion,
    state_after_reconnect: str,
) -> None:
    """Test availability follows the device's report after a reconnect."""
    mock_client.api_version = APIVersion(1, 21)
    mock_device = await mock_esphome_device(
        mock_client=mock_client,
        device_info={"devices": [SubDeviceInfo(device_id=1, name="Sub Device")]},
        entity_info=[BinarySensorInfo(key=1, name="Motion", device_id=1)],
        states=[BinarySensorState(key=1, state=True, device_id=1)],
    )

    mock_device.set_device_state(DeviceState(device_id=1, available=False))
    await hass.async_block_till_done()
    assert hass.states.is_state("binary_sensor.sub_device_motion", STATE_UNAVAILABLE)

    # The device still reports the sub-device unavailable when it supports that,
    # while a downgraded device sends nothing and cannot mark it unavailable
    await mock_device.mock_disconnect(expected_disconnect=False)
    mock_client.api_version = reconnect_api_version
    mock_device.unavailable_device_ids = {1}
    await mock_device.mock_connect()
    await hass.async_block_till_done()
    assert hass.states.is_state(
        "binary_sensor.sub_device_motion", state_after_reconnect
    )

    mock_device.set_device_state(DeviceState(device_id=1, available=True))
    await hass.async_block_till_done()
    assert hass.states.is_state("binary_sensor.sub_device_motion", STATE_ON)


async def test_sub_device_entities_wait_for_first_availability(
    hass: HomeAssistant,
    mock_client: APIClient,
    mock_esphome_device: MockESPHomeDeviceType,
) -> None:
    """Test sub-device entities stay unavailable until the device reports availability."""
    mock_device = await mock_esphome_device(
        mock_client=mock_client,
        device_info={"devices": [SubDeviceInfo(device_id=1, name="Sub Device")]},
        entity_info=[
            BinarySensorInfo(key=1, name="Motion", device_id=1),
            ButtonInfo(key=2, name="Restart", device_id=1),
        ],
        states=[BinarySensorState(key=1, state=True, device_id=1)],
    )
    assert hass.states.is_state("button.sub_device_restart", STATE_UNKNOWN)

    # Buttons write their availability on connect, before any device state
    await mock_device.mock_disconnect(expected_disconnect=False)
    mock_device.unavailable_device_ids = None
    await mock_device.mock_connect()
    await hass.async_block_till_done()
    assert hass.states.is_state("binary_sensor.sub_device_motion", STATE_UNAVAILABLE)
    assert hass.states.is_state("button.sub_device_restart", STATE_UNAVAILABLE)

    # A report that matches the last known value still ends the wait
    mock_device.set_device_state(DeviceState(device_id=1, available=True))
    await hass.async_block_till_done()
    assert hass.states.is_state("binary_sensor.sub_device_motion", STATE_ON)
    assert hass.states.is_state("button.sub_device_restart", STATE_UNKNOWN)


async def test_status_binary_sensor_follows_sub_device_availability(
    hass: HomeAssistant,
    mock_client: APIClient,
    mock_esphome_device: MockESPHomeDeviceType,
) -> None:
    """Test a status binary sensor on a sub-device follows its availability."""
    mock_device = await mock_esphome_device(
        mock_client=mock_client,
        device_info={"devices": [SubDeviceInfo(device_id=1, name="Sub Device")]},
        entity_info=[
            BinarySensorInfo(
                key=1, name="Status", device_id=1, is_status_binary_sensor=True
            )
        ],
        states=[],
    )
    assert hass.states.is_state("binary_sensor.sub_device_status", STATE_ON)

    mock_device.set_device_state(DeviceState(device_id=1, available=False))
    await hass.async_block_till_done()
    assert hass.states.is_state("binary_sensor.sub_device_status", STATE_UNAVAILABLE)

    mock_device.set_device_state(DeviceState(device_id=1, available=True))
    await hass.async_block_till_done()
    assert hass.states.is_state("binary_sensor.sub_device_status", STATE_ON)

    # The node going away is this sensor's state, not a loss of availability
    await mock_device.mock_disconnect(expected_disconnect=False)
    await hass.async_block_till_done()
    assert hass.states.is_state("binary_sensor.sub_device_status", STATE_OFF)

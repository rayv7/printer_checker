import asyncio
from pysnmp.hlapi.v1arch.asyncio import (
    SnmpDispatcher,
    CommunityData,
    UdpTransportTarget,
    ObjectType,
    ObjectIdentity,
    get_cmd
)

async def get_printer_info(ip_address):
    """
    Retrieves printer information using SNMP from the specified IP address.
    """
    transport_target = await UdpTransportTarget.create((ip_address, 161))

    errorIndication, errorStatus, errorIndex, varBinds = await get_cmd(
        SnmpDispatcher(),
        CommunityData('public', mpModel=0),
        transport_target,
        ObjectType(ObjectIdentity('SNMPv2-MIB', 'sysDescr', 0)),
    )

    if errorIndication:
        print(f"[NETWORK ERROR]: {errorIndication}")
    elif errorStatus:
        print(f"[SNMP ERROR]: {errorStatus.prettyPrint()} at {errorIndex and varBinds[int(errorIndex) - 1][0] or '?'}")
    else:
        print("[SUCCESS]: Retrieved printer information:")
        raw_data = varBinds[0][1].prettyPrint()
        parsed_info = parse_sys_descr(raw_data)
        print("\n" + "=" * 34)
        print("\tPRINTER INFORMATION")
        print("=" * 34)
        for key, value in parsed_info.items():
            print(f"{key:<15}: {value}")
        print("=" * 34 + "\n")

async def get_printer_status(ip_address):
    """
    Checks the printer status using SNMP from the specified IP address.
    """
    transport_target = await UdpTransportTarget.create((ip_address, 161))

    errorIndication, errorStatus, errorIndex, varBinds = await get_cmd(
        SnmpDispatcher(),
        CommunityData('public', mpModel=0),
        transport_target,
        ObjectType(ObjectIdentity('HOST-RESOURCES-MIB', 'hrPrinterStatus', 1))
    )

    if errorIndication:
        print(f"[NETWORK ERROR]: {errorIndication}")
    elif errorStatus:
        print(f"[SNMP ERROR]: {errorStatus.prettyPrint()} at {errorIndex and varBinds[int(errorIndex) - 1][0] or '?'}")
    else:
        status_code = varBinds[0][1].prettyPrint()
        print(f"[SUCCESS]: Printer status for ({ip_address}): {status_code}")

def status_decoder(status_code):
    """
    Decodes the printer status code into a human-readable format.
    """
    status_map = {
        1: "Other",
        2: "Unknown",
        3: "Idle / Ready",
        4: "Printing",
        5: "Warming up",
        6: "Stopped / Error"
    }
    return status_map.get(int(status_code), "Unknown")

def parse_sys_descr(raw_text):
    # Default structure
    info = {
        "Model": "Unknown",
        "Serial Number": "Unknown",
        "Firmware": "Unknown",
        "Service ID": "Unknown",
    }
    
    # Split by comma
    parts = [p.strip() for p in raw_text.split(",")]
    
    for part in parts:
        if "PID:" in part:
            info["Model"] = part.replace("PID:", "").strip()
        elif "SN:" in part:
            info["Serial Number"] = part.replace("SN:", "").strip()
        elif "FN:" in part:
            info["Firmware"] = part.replace("FN:", "").strip()
        elif "SVCID:" in part:
            info["Service ID"] = part.replace("SVCID:", "").strip()
            
    return info

def format_supply_level(current_level, max_capacity):
    """
    Converts raw SNMP marker supply values into a readable percentage or status string.
    """
    try:
        current = int(current_level)
        maximum = int(max_capacity)
    except (ValueError, TypeError):
        return f"Unreadable ({current_level} / {max_capacity})"

    if current == -3:
        return "Some Remaining (Exact % unavailable)"
    if current == -2 or maximum <= 0:
        return "Unknown / Not Reported"
    if current == -1:
        return "Other / Unlimited"
    if current == 0:
        return "0% (Empty)"

    percentage = round((current / maximum) * 100)
    percentage = max(0, min(100, percentage))
    return f"{percentage}% ({current}/{maximum})"

async def get_printer_supply_levels(ip_address):
    """
    Retrieves the toner supply levels of a printer using SNMP from the specified IP address.
    """
    transport_target = await UdpTransportTarget.create((ip_address, 161))

    errorIndication, errorStatus, errorIndex, varBinds = await get_cmd(
        SnmpDispatcher(),
        CommunityData('public', mpModel=0),
        transport_target,
        ObjectType(ObjectIdentity('1.3.6.1.2.1.43.11.1.1.6.1.1')),  # Supply description
        ObjectType(ObjectIdentity('1.3.6.1.2.1.43.11.1.1.8.1.1')),  # Supply max capacity
        ObjectType(ObjectIdentity('1.3.6.1.2.1.43.11.1.1.9.1.1'))   # Supply current level
    )

    if errorIndication:
        print(f"[NETWORK ERROR]: {errorIndication}")
    elif errorStatus:
        print(f"[SNMP ERROR]: {errorStatus.prettyPrint()} at {errorIndex and varBinds[int(errorIndex) - 1][0] or '?'}")
    else:
        raw_supply_description = varBinds[0][1].prettyPrint()
        raw_max_capacity = varBinds[1][1].prettyPrint()
        raw_current_level = varBinds[2][1].prettyPrint()

        capacity_percentage = format_supply_level(raw_current_level, raw_max_capacity)
        print(raw_supply_description)
        print(capacity_percentage)
        
def decode_error_state(raw_error_val):
    """
    Decodes hrPrinterDetectedErrorState (hex string, bytes, or int)
    into a list of active printer error/alert strings.
    """
    error_bits = [
        (0x80, "Low Paper"),
        (0x40, "No Paper"),
        (0x20, "Low Toner"),
        (0x10, "No Toner"),
        (0x08, "Door Open"),
        (0x04, "Paper Jam"),
        (0x02, "Offline"),
        (0x01, "Service Requested"),
    ]

    if raw_error_val is None:
        return []

    text = str(raw_error_val).strip()
    if not text or text.lower() in ("none", "all clear"):
        return []

    flags_byte = 0
    try:
        if text.startswith(("0x", "0X")):
            flags_byte = int(text, 16)
        elif text.isdigit():
            flags_byte = int(text)
        else:
            # Handle raw 2-character hex strings if returned without 0x prefix
            flags_byte = int(text, 16)
    except ValueError:
        return [f"Raw Alert: {text}"]

    active_alerts = [label for mask, label in error_bits if (flags_byte & mask) != 0]
    return active_alerts

if __name__ == "__main__":
    test_ip = "192.168.91.100"  
    print(f"Querying {test_ip} via SNMP...\n")
    asyncio.run(get_printer_supply_levels(test_ip))
# TODO: Add back buttons
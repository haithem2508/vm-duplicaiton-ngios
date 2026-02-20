#!/usr/bin/env python3

import subprocess
import time
import sys
import re
import socket

# Configuration
NAGIOS_HOST = '192.168.149.149'  # Change to your Nagios server IP
SNMP_COMMUNITY = 'public'
SNMP_PORT = 161
CHECK_INTERVAL = 5  # seconds

# SNMP OIDs for common metrics
CPU_LOAD_OID = '1.3.6.1.4.1.2021.10.1.3.1'  # 1-min CPU load
MEMORY_USAGE_OID = '1.3.6.1.4.1.2021.4.6.0'  # Available memory (KB)
DISK_USAGE_OID = '1.3.6.1.4.1.2021.9.1.9.1'  # Disk usage percentage

# Thresholds
CPU_THRESHOLD = 80.0
MEMORY_THRESHOLD = 1000000  # KB (low available memory triggers creation)
DISK_THRESHOLD = 85.0

# Try different SNMP libraries in order of preference
SNMP_BACKEND = None
_pysnmp_err = None

# Option 1: Try pysnmp (newer versions have different API)
try:
    from pysnmp.hlapi.v3arch.asyncio import *
    SNMP_BACKEND = 'pysnmp-v3'
except Exception as e:
    _pysnmp_err = e
    
    # Option 2: Try older pysnmp API
    try:
        from pysnmp.hlapi import *
        SNMP_BACKEND = 'pysnmp-legacy'
    except Exception as e2:
        _pysnmp_err = f"{_pysnmp_err}; {e2}"
        
        # Option 3: Try easysnmp (better C-bindings, often more reliable)
        try:
            from easysnmp import snmp_get
            SNMP_BACKEND = 'easysnmp'
        except Exception as e3:
            _pysnmp_err = f"{_pysnmp_err}; {e3}"
            
            # Option 4: Try netsnmp-python
            try:
                import netsnmp
                SNMP_BACKEND = 'netsnmp'
            except Exception as e4:
                _pysnmp_err = f"{_pysnmp_err}; {e4}"
                SNMP_BACKEND = None

if SNMP_BACKEND:
    print(f"Using SNMP backend: {SNMP_BACKEND}")
else:
    print(f"All SNMP libraries failed. Install one of: pysnmp, easysnmp, netsnmp-python")
    print(f"Or install net-snmp tools for CLI fallback.")
    print(f"Errors: {_pysnmp_err}")

def get_snmp_value_pysnmp_v3(oid):
    """Fetch value using pysnmp v3+ API (asyncio-based)"""
    import asyncio
    
    async def fetch():
        snmpEngine = SnmpEngine()
        try:
            iterator = getCmd(
                snmpEngine,
                CommunityData(SNMP_COMMUNITY),
                await UdpTransportTarget.create((NAGIOS_HOST, SNMP_PORT)),
                ContextData(),
                ObjectType(ObjectIdentity(oid))
            )
            
            errorIndication, errorStatus, errorIndex, varBinds = await iterator
            
            if errorIndication:
                print(f"SNMP Error: {errorIndication}")
                return None
            elif errorStatus:
                print(f"SNMP Error: {errorStatus.prettyPrint()}")
                return None
            else:
                for varBind in varBinds:
                    try:
                        return float(varBind[1])
                    except (ValueError, TypeError):
                        return str(varBind[1])
        finally:
            snmpEngine.closeDispatcher()
    
    try:
        return asyncio.run(fetch())
    except Exception as e:
        print(f"Exception in pysnmp v3: {e}")
        return None

def get_snmp_value_pysnmp_legacy(oid):
    """Fetch value using legacy pysnmp API"""
    try:
        iterator = getCmd(
            SnmpEngine(),
            CommunityData(SNMP_COMMUNITY),
            UdpTransportTarget((NAGIOS_HOST, SNMP_PORT)),
            ContextData(),
            ObjectType(ObjectIdentity(oid))
        )
        
        errorIndication, errorStatus, errorIndex, varBinds = next(iterator)
        
        if errorIndication:
            print(f"SNMP Error: {errorIndication}")
            return None
        elif errorStatus:
            print(f"SNMP Error: {errorStatus.prettyPrint()}")
            return None
        else:
            for varBind in varBinds:
                try:
                    return float(varBind[1])
                except (ValueError, TypeError):
                    return str(varBind[1])
    except Exception as e:
        print(f"Exception in pysnmp legacy: {e}")
        return None

def get_snmp_value_easysnmp(oid):
    """Fetch value using easysnmp (fast C-based)"""
    try:
        result = snmp_get(oid, hostname=NAGIOS_HOST, community=SNMP_COMMUNITY, version=2)
        if result:
            try:
                return float(result.value)
            except (ValueError, TypeError):
                return result.value
        return None
    except Exception as e:
        print(f"Exception in easysnmp: {e}")
        return None

def get_snmp_value_netsnmp(oid):
    """Fetch value using netsnmp-python"""
    try:
        result = netsnmp.snmpget(oid, Version=2, DestHost=NAGIOS_HOST, Community=SNMP_COMMUNITY)
        if result and result[0]:
            try:
                return float(result[0])
            except (ValueError, TypeError):
                return result[0]
        return None
    except Exception as e:
        print(f"Exception in netsnmp: {e}")
        return None

def get_snmp_value_cli(oid):
    """Fallback to snmpget CLI (net-snmp)"""
    try:
        cmd = ['snmpget', '-v2c', '-c', SNMP_COMMUNITY, f'{NAGIOS_HOST}:{SNMP_PORT}', oid, '-Ovq']
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        
        if result.returncode != 0:
            # Try without port specification
            cmd = ['snmpget', '-v2c', '-c', SNMP_COMMUNITY, NAGIOS_HOST, oid, '-Ovq']
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
        if result.returncode != 0:
            print(f"snmpget failed: {result.stderr.strip()}")
            return None
            
        out = result.stdout.strip().strip('"\'')
        
        # Try direct float parse first
        try:
            return float(out.split()[0])
        except (ValueError, IndexError):
            pass
            
        # Regex fallback for various formats
        # Match numbers including scientific notation
        m = re.search(r'[-+]?\d*\.?\d+([eE][-+]?\d+)?', out)
        if m:
            try:
                return float(m.group(0))
            except ValueError:
                pass
                
        # Return raw string if no number found
        return out if out else None
        
    except FileNotFoundError:
        print("snmpget command not found. Install net-snmp.")
        return None
    except subprocess.TimeoutExpired:
        print("snmpget timed out")
        return None
    except Exception as e:
        print(f"Exception in snmpget CLI: {e}")
        return None

def get_snmp_value(oid):
    """Route to appropriate SNMP backend"""
    if SNMP_BACKEND == 'pysnmp-v3':
        return get_snmp_value_pysnmp_v3(oid)
    elif SNMP_BACKEND == 'pysnmp-legacy':
        return get_snmp_value_pysnmp_legacy(oid)
    elif SNMP_BACKEND == 'easysnmp':
        return get_snmp_value_easysnmp(oid)
    elif SNMP_BACKEND == 'netsnmp':
        return get_snmp_value_netsnmp(oid)
    else:
        return get_snmp_value_cli(oid)

def test_host_reachable():
    """Test if SNMP port is reachable"""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(2)
        sock.connect((NAGIOS_HOST, SNMP_PORT))
        sock.close()
        return True
    except Exception as e:
        print(f"Cannot reach {NAGIOS_HOST}:{SNMP_PORT} - {e}")
        return False

def execute_ansible_playbook(playbook_path, extra_vars=None):
    """Execute Ansible playbook to create VM"""
    try:
        cmd = ['ansible-playbook', playbook_path]
        if extra_vars:
            cmd.extend(['--extra-vars', extra_vars])
        
        print(f"Executing: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            print("Ansible playbook executed successfully")
            print(result.stdout)
            return True
        else:
            print(f"Ansible playbook failed: {result.stderr}")
            return False
    except Exception as e:
        print(f"Exception executing playbook: {e}")
        return False

def check_conditions_and_create_vm():
    """Check SNMP metrics and decide if VM creation is needed"""
    print("Checking SNMP metrics...")
    
    cpu_load = get_snmp_value(CPU_LOAD_OID)
    memory_available = get_snmp_value(MEMORY_USAGE_OID)
    disk_usage = get_snmp_value(DISK_USAGE_OID)
    
    print(f"CPU Load: {cpu_load}")
    print(f"Available Memory: {memory_available} KB")
    print(f"Disk Usage: {disk_usage}%")
    
    # Validate we got actual numbers
    if cpu_load is None and memory_available is None and disk_usage is None:
        print("ERROR: Could not retrieve any SNMP metrics. Check connectivity and OIDs.")
        return False
    
    # Case 1: High CPU load
    if cpu_load is not None and isinstance(cpu_load, (int, float)) and cpu_load > CPU_THRESHOLD:
        print(f"High CPU load detected ({cpu_load}%). Creating new VM...")
        return execute_ansible_playbook(
            'create_vm.yml',
            f'vm_name=vm-cpu-{int(time.time())} vm_purpose=cpu-offload'
        )
    
    # Case 2: Low available memory
    if memory_available is not None and isinstance(memory_available, (int, float)) and memory_available < MEMORY_THRESHOLD:
        print(f"Low memory detected ({memory_available} KB). Creating new VM...")
        return execute_ansible_playbook(
            'create_vm.yml',
            f'vm_name=vm-mem-{int(time.time())} vm_purpose=memory-expansion'
        )
    
    # Case 3: High disk usage
    if disk_usage is not None and isinstance(disk_usage, (int, float)) and disk_usage > DISK_THRESHOLD:
        print(f"High disk usage detected ({disk_usage}%). Creating new VM...")
        return execute_ansible_playbook(
            'create_vm.yml',
            f'vm_name=vm-disk-{int(time.time())} vm_purpose=storage-expansion'
        )
    
    print("All metrics within normal range. No action needed.")
    return False

def main():
    """Main monitoring loop"""
    print("Starting SNMP monitoring for VM auto-creation...")
    print(f"Monitoring host: {NAGIOS_HOST}")
    print(f"Check interval: {CHECK_INTERVAL} seconds\n")
    
    # Initial connectivity test
    if not test_host_reachable():
        print(f"WARNING: Cannot reach SNMP port on {NAGIOS_HOST}")
    
    while True:
        try:
            check_conditions_and_create_vm()
            print(f"\nWaiting {CHECK_INTERVAL} seconds before next check...\n")
            time.sleep(CHECK_INTERVAL)
        except KeyboardInterrupt:
            print("\nStopping monitor...")
            sys.exit(0)
        except Exception as e:
            print(f"Unexpected error: {e}")
            time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    main()
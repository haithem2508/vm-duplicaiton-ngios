# Auto VM Creation Based on SNMP Metrics

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
sudo apt-get install libvirt-daemon-system libvirt-clients qemu-kvm virt-manager
```

2. Configure SNMP access in main.py:
   - Set NAGIOS_HOST to your Nagios server IP
   - Adjust SNMP_COMMUNITY if needed
   - Modify thresholds as required

3. Prepare base image (optional):
```bash
sudo mkdir -p /var/lib/libvirt/images
# Place your base image at /var/lib/libvirt/images/base.qcow2
```

## Run

```bash
python3 main.py
```

## Notes
- Script runs continuously and checks metrics every 60 seconds
- Adjust OIDs based on your Nagios/SNMP configuration
- Ensure user has sudo access for virsh commands

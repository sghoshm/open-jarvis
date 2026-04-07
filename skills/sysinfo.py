"""
JARVIS Skill — System Info (CPU, RAM, disk, GPU, battery)
"""
import psutil
from skills.registry import skill


@skill(
    name="sysinfo",
    description="Get live CPU, RAM, disk, network and battery stats",
    params={},
)
def sysinfo() -> str:
    lines = []

    # CPU
    cpu_pct = psutil.cpu_percent(interval=0.5)
    cpu_freq = psutil.cpu_freq()
    freq_str = f" @ {cpu_freq.current:.0f} MHz" if cpu_freq else ""
    lines.append(f"CPU: {cpu_pct}%{freq_str} | Cores: {psutil.cpu_count(logical=False)}P / {psutil.cpu_count()}L")

    # RAM
    ram = psutil.virtual_memory()
    lines.append(f"RAM: {ram.percent}% used — {ram.used // 1024**3:.1f}GB / {ram.total // 1024**3:.1f}GB")

    # Disk
    disk = psutil.disk_usage("C:\\")
    lines.append(f"Disk C: {disk.percent}% used — {disk.free // 1024**3:.1f}GB free / {disk.total // 1024**3:.1f}GB total")

    # Network
    net = psutil.net_io_counters()
    lines.append(f"Network: ↑{net.bytes_sent // 1024**2}MB sent / ↓{net.bytes_recv // 1024**2}MB received")

    # Battery
    batt = psutil.sensors_battery()
    if batt:
        status = "charging" if batt.power_plugged else "on battery"
        lines.append(f"Battery: {batt.percent:.0f}% ({status})")

    # GPU (nvidia-smi if available)
    try:
        import subprocess
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode == 0:
            for i, line in enumerate(result.stdout.strip().splitlines()):
                name, util, mem_used, mem_total, temp = [x.strip() for x in line.split(",")]
                lines.append(f"GPU{i} ({name}): {util}% util | {mem_used}/{mem_total}MB VRAM | {temp}°C")
    except Exception:
        pass

    return "\n".join(lines)


@skill(
    name="list_processes",
    description="List top running processes by CPU or memory usage",
    params={"sort_by": "cpu or memory (default: cpu)"},
)
def list_processes(sort_by: str = "cpu") -> str:
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
        try:
            procs.append(p.info)
        except Exception:
            continue

    key = "memory_percent" if sort_by.lower().startswith("mem") else "cpu_percent"
    procs.sort(key=lambda p: p.get(key, 0), reverse=True)

    lines = [f"Top processes by {sort_by}:"]
    for p in procs[:12]:
        lines.append(
            f"  PID {p['pid']:6d} | {p['name'][:30]:30s} | "
            f"CPU {p['cpu_percent']:5.1f}% | MEM {p['memory_percent']:4.1f}%"
        )
    return "\n".join(lines)

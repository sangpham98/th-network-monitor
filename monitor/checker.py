import asyncio


async def ping_host(host: str, timeout: int = 1, retry: int = 1) -> bool:
    if not host:
        return False

    if host.startswith("-"):
        raise ValueError("Invalid ping target")
    proc = await asyncio.create_subprocess_exec(
        "ping",
        "-c",
        str(max(1, retry)),
        "-i",
        "1",
        "-W",
        str(timeout),
        host,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    code = await proc.wait()
    if code not in (0, 1):
        raise RuntimeError(f"ping execution failed (exit {code})")
    return code == 0


async def check_wan(target: str, timeout: int = 1, retry: int = 1) -> bool:
    return await ping_host(target, timeout, retry)

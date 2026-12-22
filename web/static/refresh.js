const interval = document.getElementById('interval');
document.getElementById('reload').onclick = () => location.reload();
let timer;
function schedule() {
  clearInterval(timer);
  if (Number(interval.value)) {
    timer = setInterval(() => {
      if (!document.hidden && !document.querySelector('.range[open]') && !document.activeElement.closest('form,select,.column')) {
        location.reload();
      }
    }, Number(interval.value) * 1000);
  }
}
try {
  const saved = sessionStorage.getItem('thnm-refresh');
  if ([...interval.options].some(option => option.value === saved)) interval.value = saved;
} catch {}
interval.onchange = () => {
  try { sessionStorage.setItem('thnm-refresh', interval.value); } catch {}
  interval.blur();
  schedule();
};
schedule();

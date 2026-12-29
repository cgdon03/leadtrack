// Mobile menu toggle, delete confirmation, auto-dismiss flash messages.
document.getElementById('menu-btn')?.addEventListener('click', () => {
  document.getElementById('sidebar').classList.toggle('open');
});
document.querySelectorAll('form[data-confirm]').forEach((f) => {
  f.addEventListener('submit', (e) => {
    if (!confirm(f.dataset.confirm)) e.preventDefault();
  });
});
setTimeout(() => document.querySelectorAll('.flash-success').forEach((el) => el.classList.add('hide')), 4000);

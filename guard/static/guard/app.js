document.querySelector('[data-menu]')?.addEventListener('click', function () {
  const open = document.getElementById('sidebar').classList.toggle('open');
  this.setAttribute('aria-expanded', String(open));
});
document.querySelectorAll('[data-back]').forEach(button => button.addEventListener('click', () => history.back()));
document.querySelectorAll('form[data-confirm]').forEach(form => form.addEventListener('submit', event => {
  if (!window.confirm(form.dataset.confirm)) event.preventDefault();
}));
const links = [...document.querySelectorAll('.sidebar nav a')].filter(a => location.pathname.startsWith(new URL(a.href).pathname));
links.sort((a, b) => b.pathname.length - a.pathname.length)[0]?.classList.add('active');

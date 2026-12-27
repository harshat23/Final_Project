const $ = id => document.getElementById(id);
function toggleHours() { $('hours').hidden = !$('hours').hidden; }
function price() { const f = $('order'); $('total').textContent = '$' + f.bread.value * f.count.value; }
for (const f of document.forms) f.addEventListener('submit', e => {
  e.preventDefault();
  if (f.id === 'signup' && !f.email) throw new Error('The email field is missing');
  $('message').textContent = 'Thank you.';
});
if ($('note-button')) $('note-button').addEventListener('click', () => { $('note').hidden = false; });
if ($('clock')) {
  $('clock').textContent = Date.now();
  $('class-list').innerHTML = '<div class="class"><img src="rye-workshop.svg" width="120" height="80"><p>Rye workshop</p><button class="faint" id="book">Book a place</button><p id="booked"></p></div>';
  $('book').addEventListener('click', () => { $('booked').textContent = 'Booked.'; });
}

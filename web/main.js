import { play } from './case.js'
import { hall } from './scene.js'
import D from './data.json'
const f = q => ({ act: q[0], seen: q[1], due: q[2], miss: q[3], late: q[4], score: q[5] }), seen = d => d >= 28 ? '28 days or more ago' : d === 0 ? 'today' : d === 1 ? 'yesterday' : `${d} days ago`, lv = q => .1 + .9 * +q.act.at(-1) / 9
const bars = a => `<i>${[...a.padStart(8, '0')].map(c => `<u style="height:${12 + 88 * +c / 9}%"></u>`).join('')}</i>`
// [week, the learner who leaves, the learner who stays]; the seats A and B are swapped on every second question
const Q = D.pairs.filter((_, i) => i !== 6 && i !== 3).map(([w, l, s], i) => ({ w, p: i % 2 ? [f(l), f(s)] : [f(s), f(l)], leave: i % 2 ? 0 : 1 })), WHY = ['Not seen for four weeks, and the last coursework is missing. That is the clearest sign there is.', 'A good score, but not seen for 26 days. The last two weeks were silent.', 'Hard to see. The other learner looked worse, but stayed. Real life does not always follow the signs.', 'No work was missed, but activity fell from 8 to 2 in the last weeks. That is easy to overlook.', 'Nobody could have seen this one. This learner was among the busiest in the course, and left.', 'Both had missed work. But this one had also been silent for four weeks or more.']
play({
  repo: 'learner-dropout-early-warning', world: hall, look: { exposure: 1.05, bloom: .42, threshold: .95, vignette: .6 }, env: .4, bakeAt: [0, 3, 2], first: { week: 3, now: true }, replay: 'Make the calls',
  views: { intro: t => t ? [[0, 4.0, 8.2], [0, 1.1, -2], 58] : [[2.6, 3.6, 7.2], [-1.9, 2.2, -2], 54], play: t => t ? [[0, 5.0, 7.4], [0, .1, -1.6], 60] : [[0, 4.6, 6.6], [0, .75, -1.6], 54], story: t => t ? [[0, 4.2, 8.2], [0, .9, -2], 58] : [[-2.2, 3.8, 7.2], [2.0, 2.1, -2], 54] },
  game(api) {
    let i = 0; const ok = []
    const card = (q, k, r) => `<button class="ln ${r === undefined ? '' : r === k ? 'gone' : 'stay'}" data-k="${k}" ${r === undefined ? '' : 'disabled'}><b>${'AB'[k]}</b><span>Last seen <em>${seen(q.seen)}</em></span><span>${q.miss ? `<em>${q.miss} of ${q.due}</em> pieces of work missed` : 'No work missed'}${q.score >= 0 ? `, average <em>${q.score}</em>` : ''}</span>${bars(q.act)}<small>${r === undefined ? 'Activity, last eight weeks' : r === k ? 'Left within four weeks' : 'Stayed'}</small></button>`
    const ask = () => { const q = Q[i]; api.dots(6, i, ok); api.set({ week: q.w, ab: i + 1, lv: q.p.map(lv) }); const e = api.html(q.p.map((p, k) => card(p, k)).join('')); api.say(`Week ${q.w}. Who do you call?`, i ? 'One of these two will leave the course within four weeks.' : 'Two real learners, one phone call. One of them will leave the course within four weeks. Who?'); api.acts([], false); e.querySelectorAll('.ln').forEach(b => b.onclick = () => take(+b.dataset.k)) }
    const take = k => { const q = Q[i], good = k === q.leave; ok.push(good); api.dots(6, i, ok); api.html(q.p.map((p, j) => card(p, j, q.leave)).join('')); api.set({ lv: q.p.map((p, j) => j === q.leave ? 0 : 1) }); api.snd[good ? 'good' : 'bad'](); api.say(good ? 'You called the right one' : 'The other lamp went out', WHY[i]); api.acts([[i === 5 ? 'See the result' : 'Next call', () => { i++; i < 6 ? ask() : end() }, 'go']]) }
    const end = () => { const n = ok.filter(Boolean).length; api.set({ ab: null, week: 23 }); api.dials([['Right calls', n, ' of 6', n / 6], ['By luck', 3, ' of 6', .5]]); api.say(`${n} of 6`, 'Two signs do most of the work: missed coursework, and days of silence. But some people leave with no sign at all.'); api.acts([['See the answer', api.story, 'go'], ['Play again', api.again]]) }
    ask()
  },
  steps: [
    ['24%', 'of leavers reached with very few calls', 'If you can only call 2 of 100 learners a week, a machine learning model reaches 24% of those who leave. A simple rule reaches 18%, and luck 7%.', { week: 3, ab: null }],
    ['69%', 'for both, when there are more callers', 'With 10 calls for 100 learners, the simple rule is as good as the model. A team that size does not need machine learning.', { week: 11, ab: null }],
    ['6.3%', 'of those who missed their last work leave', 'Within 28 days. Among learners who handed in everything it is 1.7%. No other sign is as clear.', { week: 15, ab: null }],
    ['One third', 'gone before the first piece of work', 'In one course, 91 of 100 were there on day one, but only 57 handed in the first piece. So call before that date, not after it.', { week: 19, ab: null }],
    ['32,593', 'real enrolments at the Open University', 'Tested on a new group of students that the model had never seen. It predicts who leaves, not whether a call would keep them. <a href="tool/">Open the full hall</a> with all 240 lamps.', { week: 23, ab: null }]]
})

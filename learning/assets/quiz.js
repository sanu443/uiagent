// Multiple-choice quiz with instant feedback. Reused by every lesson.
//
// Markup:
//   <div class="quiz">
//     <div class="q" data-answer="2">          <!-- 1-based index of the right option -->
//       <p>Question?</p>
//       <div class="opts"><button class="opt">A</button> ... </div>
//       <div class="why">Explanation shown after answering.</div>
//     </div>
//     <p class="score"></p>
//   </div>
//
// One attempt per question (retrieval practice: commit to an answer first), then the explanation opens.
document.querySelectorAll(".quiz").forEach((quiz) => {
  const qs = [...quiz.querySelectorAll(".q")];
  const score = quiz.querySelector(".score");
  let right = 0, done = 0;
  const update = () => {
    if (score) score.textContent = done === qs.length
      ? `Score: ${right} / ${qs.length}. Wrong ones? Re-read that section, then come back tomorrow and try again.`
      : `${done} of ${qs.length} answered.`;
  };
  qs.forEach((q) => {
    const answer = Number(q.dataset.answer);
    const opts = [...q.querySelectorAll("button.opt")];
    opts.forEach((btn, i) => btn.addEventListener("click", () => {
      opts.forEach((b) => (b.disabled = true));
      opts[answer - 1].classList.add("right");
      if (i + 1 === answer) right++; else btn.classList.add("wrong");
      done++;
      q.classList.add("answered");
      update();
    }));
  });
  update();
});

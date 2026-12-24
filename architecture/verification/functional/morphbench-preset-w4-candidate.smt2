(let ((publish (and (= validVector 1) (= triMatch 1) (= nifMatch 1))))
  (and (= applied publish) (= nextState (ite publish candidate prior))))

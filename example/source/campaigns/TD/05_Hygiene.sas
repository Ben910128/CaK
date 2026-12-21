%hygiene;
%let month=202610;
data work.prior;
    set wrk.last_target_&month.;
run;

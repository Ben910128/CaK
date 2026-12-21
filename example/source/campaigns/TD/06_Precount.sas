proc sql;
    select count(*) as cnt from wrk.clean
    where balance >= &min_bal.;
quit;

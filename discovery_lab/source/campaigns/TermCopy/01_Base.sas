%let asof=31DEC2026;
proc sql;
 create table wrk.base as
 select cust_id, sum(principal)/10000 as td_due_amt
 from ods.term_contract
 where currency='CNY' and active_flag='Y'
 and not missing(principal)
 and maturity_dt between "&asof."d and "&asof."d+30
 group by cust_id having sum(principal)>=100000;
quit;

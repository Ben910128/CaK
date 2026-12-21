/* 以相对日期计算窗口，客户号和本金列均改名。 */
%let asof=30NOV2026;
proc sql;
  create table work.active as
  select cust_id as customer_no, principal as amount, maturity_dt
  from ods.term_contract
  where currency='USD' and active_flag='Y' and not missing(principal);
quit;
data work.due;
  set work.active;
  days_to_due=maturity_dt-"&asof."d;
  if days_to_due >= 0 and days_to_due <= 90;
run;
proc sql;
  create table work.total as
  select customer_no, sum(amount) as total_amt
  from work.due group by customer_no;
quit;
data wrk.base;
  set work.total;
  maturity_balance=total_amt/10000;
  keep customer_no maturity_balance;
run;

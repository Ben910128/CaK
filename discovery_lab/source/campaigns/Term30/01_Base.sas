/* 按客户汇总当日至当日加 30 天内到期的有效合同。 */
%let asof=30NOV2026;
%let floor_amt=50000;
proc sql;
  create table wrk.base as
  select cust_id, sum(principal)/10000 as metric_wan
  from ods.term_contract
  where maturity_dt between "&asof."d and "&asof."d+30
  and active_flag='Y' and currency='CNY' and not missing(principal)
  group by cust_id
  having sum(principal)>=&floor_amt.;
quit;

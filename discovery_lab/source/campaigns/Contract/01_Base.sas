proc sql;
 create table wrk.base as
 select cust_id,contract_id,principal,maturity_dt
 from ods.term_contract where active_flag='Y';
quit;

proc sql;
 create table wrk.base as
 select cust_id,month,sum(balance) as total_balance
 from ods.history group by cust_id,month;
quit;

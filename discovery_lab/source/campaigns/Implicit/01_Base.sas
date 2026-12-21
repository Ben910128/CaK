/* 客户准入由匿名聚合与子集 IF 决定。 */
proc sql;
 create table work.eligible as
 select cust_id from ods.account
 group by cust_id having sum(balance)>=500000;
quit;
proc sql;
 create table work.joined as
 select a.cust_id,b.birth_dt,b.region,b.status
 from work.eligible a inner join ods.customer_202611 b
 on a.cust_id=b.cust_id;
quit;
data wrk.base;
 set work.joined;
 temp1=year(birth_dt);
 if intck('year',birth_dt,"30NOV2026"d,'continuous')>=60;
 keep cust_id region status;
run;
proc sql;
 create table work.audit as
 select max(balance) as qc_max from ods.account;
quit;

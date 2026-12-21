/* CUSTOMER 仅是账户持有人。账户主键见元数据。 */
data wrk.base;
  set ods.account;
  if balance>0;
run;

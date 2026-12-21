proc sql;
    create table work.bal as
    select cust_id, sum(amount) as balance
    from ods.deposit
    where dt = "&biz_dt."
    group by cust_id
    having calculated balance >= &min_bal.;
quit;

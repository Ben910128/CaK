proc sql;
    create table work.merged as
    select a.cust_id, a.age, a.status, b.balance
    from work.customer a
    inner join work.bal b on a.cust_id = b.cust_id;
quit;
